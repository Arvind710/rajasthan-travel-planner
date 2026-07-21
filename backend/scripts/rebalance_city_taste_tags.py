"""Rebalance city-level taste_tags so totals reflect verified content depth.

Why (found live 2026-07-21, trip 647d7988): the enrichment's derived city tag
weights gave Nagaur the highest summed weight in the state (29.7 vs Jaipur's
23.8). `taste_score` is monotone in summed tag weight for a uniform taste
vector, so EVERY vague prompt ("4 friends, first time, have a good time")
deterministically routed to Nagaur -- then Banswara, then Kota -- while the
iconic anchor cities never won. The tag MIX per city was fine; the TOTALS
carried no signal.

What this does (derived signal, no fabricated facts -- same standing as the
enrichment's own derived weights):
1. Scales each city's interest-tag weights so the city total equals
   12 + 22*sqrt(schedulable_units / max_units)  (individual weights capped
   at 9.5) -- totals now encode how much verified, schedulable KB content
   the city actually has. Per-city tag RATIOS are preserved.
2. Upserts a structural `iconic` tag on the classic first-timer anchors so
   the iconic/offbeat dial (0=iconic) finally has something to act on at the
   city level: weight 5.0 for the big five, 3.0 for the second ring.

Usage:
    DATABASE_URL=postgresql://... python3 scripts/rebalance_city_taste_tags.py [--dry-run]
"""

import asyncio
import math
import os
import sys

import asyncpg

ICONIC_ANCHORS = {
    "jaipur": 5.0, "udaipur": 5.0, "jodhpur": 5.0, "jaisalmer": 5.0, "pushkar": 5.0,
    "bikaner": 3.0, "ranthambore": 3.0, "mount_abu": 3.0, "chittorgarh": 3.0, "bundi": 3.0,
}
STRUCTURAL_TAGS = {"iconic", "offbeat"}  # never scaled -- they carry dial semantics, not interest mass


async def main() -> None:
    dry_run = "--dry-run" in sys.argv
    dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)
    try:
        units = {
            r["city_id"]: r["n"]
            for r in await conn.fetch(
                """
                SELECT city_id, sum(n)::int AS n FROM (
                    SELECT city_id, count(*) AS n FROM attractions WHERE NOT defunct GROUP BY city_id
                    UNION ALL
                    SELECT city_id, count(*) FROM experiences WHERE NOT defunct GROUP BY city_id
                    UNION ALL
                    SELECT city_id, count(*) FROM viewpoints WHERE NOT defunct GROUP BY city_id
                ) u GROUP BY city_id
                """
            )
        }
        max_units = max(units.values()) if units else 1

        rows = await conn.fetch(
            "SELECT entity_id, tag, weight FROM taste_tags WHERE entity_table='cities' ORDER BY entity_id, tag"
        )
        by_city: dict[str, list] = {}
        for r in rows:
            by_city.setdefault(r["entity_id"], []).append(r)

        for city_id in sorted(by_city):
            tags = by_city[city_id]
            interest = [r for r in tags if r["tag"] not in STRUCTURAL_TAGS]
            current_total = sum(r["weight"] for r in interest)
            if current_total <= 0:
                continue
            u = units.get(city_id, 0)
            target_total = 12.0 + 22.0 * math.sqrt(u / max_units)
            scale = target_total / current_total
            new_weights = {r["tag"]: min(9.5, round(r["weight"] * scale, 1)) for r in interest}
            print(
                f"{city_id:16s} units={u:4d} total {current_total:5.1f} -> "
                f"{sum(new_weights.values()):5.1f} (target {target_total:5.1f})"
            )
            if not dry_run:
                for tag, w in new_weights.items():
                    await conn.execute(
                        "UPDATE taste_tags SET weight=$1 WHERE entity_table='cities' AND entity_id=$2 AND tag=$3",
                        w, city_id, tag,
                    )

        for city_id, w in sorted(ICONIC_ANCHORS.items()):
            existing = await conn.fetchval(
                "SELECT weight FROM taste_tags WHERE entity_table='cities' AND entity_id=$1 AND tag='iconic'",
                city_id,
            )
            action = "update" if existing is not None else "insert"
            print(f"{city_id:16s} iconic={w} ({action})")
            if not dry_run:
                if existing is not None:
                    await conn.execute(
                        "UPDATE taste_tags SET weight=$1 WHERE entity_table='cities' AND entity_id=$2 AND tag='iconic'",
                        w, city_id,
                    )
                else:
                    await conn.execute(
                        "INSERT INTO taste_tags (entity_table, entity_id, tag, weight) VALUES ('cities', $1, 'iconic', $2)",
                        city_id, w,
                    )
        print("DRY RUN -- nothing written" if dry_run else "done")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())

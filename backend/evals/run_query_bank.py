import asyncio
import os
from datetime import date, datetime, timezone

import yaml
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '.env'))
os.environ['DATABASE_URL'] = os.environ.get('DATABASE_URL', '').replace('postgresql://', 'postgresql+asyncpg://')

# noqa: E402 below - these must follow load_dotenv()/env rewrite above
from app.dal.discover import query  # noqa: E402
from app.db.session import async_session_maker  # noqa: E402


async def run_evals():
    yaml_path = os.path.join(os.path.dirname(__file__), 'query_bank.yaml')
    with open(yaml_path, 'r') as f:
        data = yaml.safe_load(f)

    queries = data.get("queries", [])

    passed = 0
    failed = []

    print(f"Starting Query Bank Evaluation (v0) - {len(queries)} queries")
    print("-" * 50)

    async with async_session_maker() as session:
        for q in queries:
            text = q['text']
            min_ent = q['expected_entities_min']

            # Use discover.query to fan out and get results
            results = await query(session, text_query=text)

            if len(results) >= min_ent:
                passed += 1
                # print(f"✅ {text} (Found: {len(results)})")
            else:
                failed.append((text, len(results), min_ent))
                print(f"❌ {text} (Found: {len(results)}, Expected: {min_ent})")

    print("-" * 50)
    pass_rate = passed / len(queries) if queries else 1.0
    print(f"Evaluation Complete: {passed}/{len(queries)} Passed ({pass_rate*100:.1f}%)")

    if failed:
        print("\nFailed Queries:")
        for t, f_count, e_count in failed:
            print(f" - '{t}': got {f_count}, wanted {e_count}")
        _file_backlog(failed)

    return pass_rate


def _file_backlog(failed: list[tuple[str, int, int]]) -> None:
    """Phase 9 §4.1: "failures auto-append to an ingestion backlog file" --
    each query that didn't clear its `expected_entities_min` bar becomes a
    row an ingestion sprint can pick up (what's missing, and roughly which
    KB domain it implies), never silently dropped. Appends (idempotent per
    run date -- reruns the same day update in place rather than duplicate)."""
    backlog_path = os.path.join(os.path.dirname(__file__), "ingestion_backlog.yaml")
    today = date.today().isoformat()

    existing: dict = {"runs": []}
    if os.path.exists(backlog_path):
        with open(backlog_path) as f:
            existing = yaml.safe_load(f) or {"runs": []}

    existing["runs"] = [r for r in existing.get("runs", []) if r.get("date") != today]
    existing["runs"].append(
        {
            "date": today,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "failures": [
                {"text": t, "found": f_count, "expected_min": e_count, "status": "open"}
                for t, f_count, e_count in failed
            ],
        }
    )
    with open(backlog_path, "w") as f:
        yaml.safe_dump(existing, f, sort_keys=False, allow_unicode=True)
    print(f"\n{len(failed)} failing quer{'y' if len(failed) == 1 else 'ies'} filed to {backlog_path}")


if __name__ == "__main__":
    rate = asyncio.run(run_evals())
    if rate < 0.95:
        raise SystemExit(f"query bank pass rate {rate*100:.1f}% below the 95% CI gate")

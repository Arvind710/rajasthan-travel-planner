"""Backfill KB row embeddings for semantic ranking (product item #1).

Computes a 384-dim embedding (BAAI/bge-small, local -- zero LLM budget) for
every entity row that needs one and stores it in the `embedding` column with
the current `EMBEDDING_VERSION`. "Needs one" = no embedding yet, or one
stamped with an older version (so bumping the model / text recipe re-embeds
cleanly; `dal.retrieve.similar` refuses mixed versions).

Text source is the row's `search_text`; when that's absent it falls back to
`name` + `description`, so a sparsely-enriched row still gets a usable vector.

Safe to interrupt: it commits per 100-row batch, so a SIGKILL (the sandbox
does this to long jobs -- see CLAUDE.md/KB-enrichment lessons) only loses the
in-flight batch, and a re-run resumes via the same "needs embedding" filter.
Nothing here changes ranking until `ENABLE_SEMANTIC_RANKING` is turned on.

Usage:
    python scripts/embed_pending.py                     # every entity table
    python scripts/embed_pending.py stays,restaurants   # just these tables
    python scripts/embed_pending.py --force             # re-embed everything
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import or_, select, update  # noqa: E402

from app.dal.embeddings import embed_batch  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.db.session import async_session_maker  # noqa: E402
from app.settings import settings  # noqa: E402

_BATCH = 100


def _text_for(row: object) -> str | None:
    search_text = getattr(row, "search_text", None)
    if search_text:
        return str(search_text)
    parts = [str(p) for p in (getattr(row, "name", None), getattr(row, "description", None)) if p]
    return ". ".join(parts) or None


async def embed_pending(only_tables: set[str] | None, force: bool) -> None:
    version = settings.EMBEDDING_VERSION
    async with async_session_maker() as session:
        for table in Base.metadata.sorted_tables:
            if "embedding" not in table.columns or "search_text" not in table.columns:
                continue
            if only_tables and table.name not in only_tables:
                continue

            stmt = select(table)
            if not force:
                stmt = stmt.where(
                    or_(
                        table.c.embedding.is_(None),
                        table.c.embedding_version.is_(None),
                        table.c.embedding_version != version,
                    )
                )
            rows = (await session.execute(stmt)).fetchall()
            pending: list[tuple[str, str]] = []
            for r in rows:
                txt = _text_for(r)
                if txt:
                    pending.append((r.id, txt))
            if not pending:
                continue

            for start in range(0, len(pending), _BATCH):
                chunk = pending[start : start + _BATCH]
                embeddings = embed_batch([txt for _, txt in chunk])
                for (rid, _txt), emb in zip(chunk, embeddings, strict=True):
                    await session.execute(
                        update(table).where(table.c.id == rid).values(embedding=emb, embedding_version=version)
                    )
                await session.commit()
                print(f"{table.name}: {min(start + _BATCH, len(pending))}/{len(pending)} embedded (v{version})")
            print(f"{table.name}: done, {len(pending)} rows.")
    print("Embedding backfill complete.")


def _parse_args(argv: list[str]) -> tuple[set[str] | None, bool]:
    force = "--force" in argv
    positional = [a for a in argv if not a.startswith("-")]
    only = {t.strip() for a in positional for t in a.split(",") if t.strip()} or None
    return only, force


if __name__ == "__main__":
    _only, _force = _parse_args(sys.argv[1:])
    asyncio.run(embed_pending(_only, _force))

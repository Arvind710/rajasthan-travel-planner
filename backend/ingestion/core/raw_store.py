import gzip
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .source import RawRecord

RAW_DIR = Path("data/raw")


def _parse_fetched_at(raw: str) -> datetime:
    """Some raw cache files were written before all sources consistently
    used timezone-aware fetched_at (see ingestion/normalize/resolve.py's
    same-tier comparison) -- normalize naive timestamps to UTC-aware here,
    the single seam every offline-replayed record passes through, rather
    than relying on every source's fetch() to have been fixed."""
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed

# EC-E-14: below this free-space ratio, ingestion halts cleanly pre-write
# rather than risk a partial write or a corrupted Postgres transaction.
DISK_FREE_RATIO_THRESHOLD = 0.10


class DiskPressureError(Exception):
    """Raised pre-write when free disk space is below the safety threshold."""


class RawStore:
    def __init__(self, base_dir: Path = RAW_DIR):
        self.base_dir = base_dir

    def _get_path(self, source_name: str, url: str, fetched_at: datetime) -> Path:
        date_str = fetched_at.strftime("%Y-%m-%d")
        url_hash = hashlib.sha1(url.encode()).hexdigest()
        path = self.base_dir / source_name / date_str / f"{url_hash}.json.gz"
        return path

    def check_disk_space(self) -> float:
        """Returns the free-space ratio (0.0-1.0) of the filesystem backing
        this store. Walks up to the nearest existing ancestor if base_dir
        hasn't been created yet."""
        probe = self.base_dir
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        total, _used, free = shutil.disk_usage(str(probe))
        return free / total if total else 1.0

    def save(self, record: RawRecord):
        free_ratio = self.check_disk_space()
        if free_ratio < DISK_FREE_RATIO_THRESHOLD:
            raise DiskPressureError(
                f"Disk space {free_ratio:.1%} free, below the "
                f"{DISK_FREE_RATIO_THRESHOLD:.0%} safety threshold -- ingestion halted pre-write."
            )

        path = self._get_path(record.source_name, record.url, record.fetched_at)
        path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "source_name": record.source_name,
            "url": record.url,
            "fetched_at": record.fetched_at.isoformat(),
            "status_code": record.status_code,
            "headers": record.headers,
            "body": record.body if isinstance(record.body, str) else record.body.decode('utf-8', errors='replace')
        }

        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(data, f)

    def load(self, source_name: str, url: str, date: datetime) -> RawRecord | None:
        path = self._get_path(source_name, url, date)
        if not path.exists():
            return None

        with gzip.open(path, "rt", encoding="utf-8") as f:
            data = json.load(f)

        return RawRecord(
            source_name=data["source_name"],
            url=data["url"],
            fetched_at=_parse_fetched_at(data["fetched_at"]),
            status_code=data["status_code"],
            headers=data["headers"],
            body=data["body"]
        )

    def iter_source(self, source_name: str):
        source_dir = self.base_dir / source_name
        if not source_dir.exists():
            return

        for path in source_dir.rglob("*.json.gz"):
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
                yield RawRecord(
                    source_name=data["source_name"],
                    url=data["url"],
                    fetched_at=_parse_fetched_at(data["fetched_at"]),
                    status_code=data["status_code"],
                    headers=data["headers"],
                    body=data["body"]
                )

    def rotate(self, source_name: str, keep_last_n: int = 5) -> int:
        """EC-E-14: prunes superseded raw fetches for a source, keeping only
        the most recent `keep_last_n` dated snapshots per URL. Returns the
        number of files removed."""
        source_dir = self.base_dir / source_name
        if not source_dir.exists():
            return 0

        by_url_hash: dict[str, list[Path]] = {}
        for path in source_dir.rglob("*.json.gz"):
            url_hash = path.name.split(".")[0]
            by_url_hash.setdefault(url_hash, []).append(path)

        removed = 0
        for paths in by_url_hash.values():
            paths.sort(key=lambda p: p.parent.name, reverse=True)
            for stale in paths[keep_last_n:]:
                stale.unlink()
                removed += 1
        return removed

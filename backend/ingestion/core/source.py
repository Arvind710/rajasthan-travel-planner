from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Protocol

from pydantic import BaseModel


@dataclass
class FetchTask:
    url: str
    method: str = "GET"
    headers: dict[str, str] | None = None
    params: dict[str, Any] | None = None
    data: Any = None
    metadata: dict[str, Any] | None = None
    check_robots: bool = True

@dataclass
class RawRecord:
    source_name: str
    url: str
    fetched_at: datetime
    status_code: int
    headers: dict[str, str]
    body: bytes | str

class NormalizedRecord(BaseModel):
    table_name: str
    data: dict[str, Any]

class Source(Protocol):
    name: str
    tier: int
    domains: list[str]

    def discover(self) -> Iterable[FetchTask]:
        ...

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        ...

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        ...

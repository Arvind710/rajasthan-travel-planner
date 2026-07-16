from pydantic import BaseModel


class ExtractTastesResult(BaseModel):
    tags: list[str] = []


class RewriteProseResult(BaseModel):
    text: str


class StoryCapsuleResult(BaseModel):
    title: str
    capsule: str
    tell_when: str

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FileChange:
    path: str
    additions: int = 0
    deletions: int = 0
    status: str = "modified"  # added | removed | modified | renamed


@dataclass
class Change:
    """One unit of shipped work: a merged PR, or a direct commit."""

    kind: str  # "pr" | "commit"
    ref: str  # "#123" or short sha
    title: str
    url: str
    author: str = ""
    body: str = ""
    labels: list[str] = field(default_factory=list)
    files: list[FileChange] = field(default_factory=list)
    files_truncated: bool = False

    @property
    def additions(self) -> int:
        return sum(f.additions for f in self.files)

    @property
    def deletions(self) -> int:
        return sum(f.deletions for f in self.files)


@dataclass
class Risk:
    ref: str
    title: str
    url: str
    reasons: list[str]


@dataclass
class Report:
    repo: str
    days: int
    new: list[str]
    improved: list[str]
    fixed: list[str]
    risks: list[Risk]
    change_count: int
    used_llm: bool
    notes: list[str] = field(default_factory=list)  # caveats shown to user
    timings: dict[str, float] = field(default_factory=dict)

from datetime import datetime

from pydantic import BaseModel, Field


class LogEntry(BaseModel):
    timestamp: datetime | None = None
    line: str
    labels: dict[str, str] = Field(default_factory=dict)
    source: str = "manual"


class LokiQuery(BaseModel):
    query: str = '{level="error"}'
    source_id: int | None = None
    limit: int = Field(default=100, ge=1, le=500)
    since_minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)


class AnalyzeRequest(BaseModel):
    logs: list[LogEntry] = Field(default_factory=list, max_length=500)
    question: str | None = None
    source_id: int | None = None
    repository_ids: list[int] = Field(default_factory=list, max_length=20)
    model_id: int | None = None


class CodeReference(BaseModel):
    path: str
    line: int | None = None
    reason: str


class AnalysisResult(BaseModel):
    title: str = Field(min_length=1, max_length=40)
    reportable: bool = False
    summary: str
    root_cause: str
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]
    code_references: list[CodeReference]
    suggested_fix: str
    next_steps: list[str]


class InputTriageResult(BaseModel):
    relevant: bool
    reason: str


class AnomalyCheckResult(BaseModel):
    fixed: bool
    summary: str

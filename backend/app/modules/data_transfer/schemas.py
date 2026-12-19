"""Data transfer request and result contracts."""

from typing import Literal

from pydantic import BaseModel

ReportType = Literal["interactions", "samples", "followups"]
FileFormat = Literal["csv", "xlsx"]


class ImportIssue(BaseModel):
    row: int
    status: Literal["duplicate", "invalid"]
    reason: str


class ImportResult(BaseModel):
    preview: bool
    total: int
    valid: int
    imported: int
    skipped: int
    invalid: int
    issues: list[ImportIssue]

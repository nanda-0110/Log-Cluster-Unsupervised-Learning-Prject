"""Safe response models for transient diagnostic-log privacy scans."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.privacy_scanner import PrivacyCategory


class PrivacyCategoryCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: PrivacyCategory
    label: str
    count: int = Field(ge=0)


class PrivacyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: PrivacyCategory
    line_number: int = Field(ge=1)
    start_column: int = Field(ge=0)
    end_column: int = Field(gt=0)
    confidence: Literal["high", "medium"]
    detection_type: str
    redacted_preview: str


class PrivacyScanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    size_bytes: int = Field(ge=0)
    scan_status: Literal["completed"] = "completed"
    match_count: int = Field(ge=0)
    affected_line_count: int = Field(ge=0)
    category_counts: list[PrivacyCategoryCount]
    findings: list[PrivacyFinding]

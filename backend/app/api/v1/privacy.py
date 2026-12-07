"""Stateless privacy scanning and redaction endpoints."""

import asyncio
import logging
from pathlib import PurePosixPath
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import Response

from app.core.exceptions import AppError
from app.schemas.privacy import (
    PrivacyCategoryCount,
    PrivacyFinding,
    PrivacyScanResponse,
)
from app.services.log_uploads import read_log_upload_text, safe_log_filename
from app.services.privacy_scanner import (
    CATEGORY_LABELS,
    PRIVACY_CATEGORIES,
    PrivacyCategory,
    PrivacyMatch,
    redact_log_text,
    scan_log_text,
)

router = APIRouter(prefix="/privacy", tags=["privacy"])
logger = logging.getLogger(__name__)


def _redacted_filename(filename: str) -> str:
    suffix = PurePosixPath(filename).suffix
    stem = filename[: -len(suffix)] if suffix else filename
    return f"{stem}.redacted{suffix}"


def _parse_categories(raw_categories: str) -> set[PrivacyCategory]:
    selected = {
        category.strip().lower()
        for category in raw_categories.split(",")
        if category.strip()
    }
    allowed = set(PRIVACY_CATEGORIES)
    if not selected or not selected.issubset(allowed):
        raise AppError(
            "invalid_privacy_categories",
            "Select one or more supported redaction categories.",
            422,
        )
    return {
        category
        for category in PRIVACY_CATEGORIES
        if category in selected
    }


def _scan_response(
    filename: str,
    size_bytes: int,
    matches: list[PrivacyMatch],
) -> PrivacyScanResponse:
    category_counts = {
        category: sum(match.category == category for match in matches)
        for category in PRIVACY_CATEGORIES
    }
    return PrivacyScanResponse(
        filename=filename,
        size_bytes=size_bytes,
        match_count=len(matches),
        affected_line_count=len({match.line_number for match in matches}),
        category_counts=[
            PrivacyCategoryCount(
                category=category,
                label=CATEGORY_LABELS[category],
                count=category_counts[category],
            )
            for category in PRIVACY_CATEGORIES
        ],
        findings=[
            PrivacyFinding(
                category=match.category,
                line_number=match.line_number,
                start_column=match.start_column,
                end_column=match.end_column,
                confidence=match.confidence,
                detection_type=match.detection_type,
                redacted_preview=match.redacted_preview,
            )
            for match in matches
        ],
    )


@router.post("/scan", response_model=PrivacyScanResponse)
async def scan_log_file(
    request: Request,
    x_file_name: Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)],
) -> PrivacyScanResponse:
    filename = safe_log_filename(x_file_name)
    text, size_bytes = await read_log_upload_text(request)
    matches = await asyncio.to_thread(scan_log_text, text)
    return _scan_response(filename, size_bytes, matches)


@router.post("/redact")
async def redact_log_file(
    request: Request,
    x_file_name: Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)],
    categories: Annotated[str, Query(max_length=128)] = "",
) -> Response:
    filename = safe_log_filename(x_file_name)
    selected_categories = _parse_categories(categories)
    logger.debug(
        "Privacy redaction category IDs: %s",
        sorted(selected_categories),
    )
    text, _ = await read_log_upload_text(request)
    matches = await asyncio.to_thread(scan_log_text, text)
    redacted_text = await asyncio.to_thread(
        redact_log_text,
        text,
        matches,
        selected_categories,
    )
    output_filename = _redacted_filename(filename)
    return Response(
        content=redacted_text.encode("utf-8"),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(output_filename, safe='')}",
            "X-Content-Type-Options": "nosniff",
        },
    )

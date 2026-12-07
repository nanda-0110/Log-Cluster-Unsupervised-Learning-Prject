"""Shared in-memory validation for supported text-log uploads."""

import re
import unicodedata
from pathlib import PurePosixPath
from urllib.parse import unquote

from fastapi import Request

from app.core.exceptions import AppError
from app.services import privacy_scanner

_ALLOWED_MEDIA_TYPES = frozenset(
    {
        "application/json",
        "application/octet-stream",
        "application/x-ndjson",
        "text/plain",
        "text/x-log",
    }
)
_SAFE_FILENAME_CHARS_RE = re.compile(r"[^\w .()\-]", re.UNICODE)
_MAX_UPLOAD_FILENAME_LENGTH = 255


def safe_log_filename(raw_filename: str) -> str:
    """Return a path-free supported filename suitable for display or download."""
    try:
        decoded = unquote(raw_filename, errors="strict")
    except UnicodeDecodeError as error:
        raise AppError(
            "invalid_filename",
            "The uploaded filename is invalid.",
            422,
        ) from error

    basename = decoded.replace("\\", "/").rsplit("/", 1)[-1]
    basename = "".join(
        character
        for character in basename
        if unicodedata.category(character) != "Cc"
    )
    basename = _SAFE_FILENAME_CHARS_RE.sub("_", basename).strip(" .")
    suffix = PurePosixPath(basename).suffix.lower()
    if suffix not in privacy_scanner.ALLOWED_LOG_EXTENSIONS:
        raise AppError(
            "unsupported_log_file_type",
            "Upload a supported plain-text log file.",
            415,
        )
    stem = basename[: -len(suffix)].strip(" .") or "diagnostic"
    maximum_stem_length = _MAX_UPLOAD_FILENAME_LENGTH - len(suffix)
    return f"{stem[:maximum_stem_length]}{suffix}"


async def read_log_upload_text(request: Request) -> tuple[str, int]:
    """Read a bounded UTF-8 request body without writing it to disk."""
    media_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if media_type and media_type not in _ALLOWED_MEDIA_TYPES:
        raise AppError(
            "unsupported_log_file_type",
            "Upload a supported plain-text log file.",
            415,
        )

    contents = bytearray()
    async for chunk in request.stream():
        contents.extend(chunk)
        if len(contents) > privacy_scanner.MAX_UPLOAD_BYTES:
            raise AppError(
                "upload_too_large",
                "The uploaded log exceeds the 10 MiB size limit.",
                413,
            )
    if not contents:
        raise AppError("empty_upload", "The uploaded log file is empty.", 422)
    try:
        text = contents.decode("utf-8")
    except UnicodeDecodeError:
        raise AppError(
            "invalid_log_encoding",
            "The uploaded log must be UTF-8 encoded text.",
            422,
        ) from None
    if "\x00" in text:
        raise AppError(
            "invalid_log_content",
            "The uploaded file does not appear to be a text log.",
            415,
        )
    return text, len(contents)

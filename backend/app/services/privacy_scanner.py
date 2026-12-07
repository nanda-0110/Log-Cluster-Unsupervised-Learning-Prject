"""Pattern-based detection and in-memory redaction for diagnostic logs."""

from __future__ import annotations

import ipaddress
import re
from bisect import bisect_right
from dataclasses import dataclass
from typing import Literal

PrivacyCategory = Literal["email", "ipv4", "secret", "password", "authorization"]

PRIVACY_CATEGORIES: tuple[PrivacyCategory, ...] = (
    "email",
    "ipv4",
    "secret",
    "password",
    "authorization",
)

CATEGORY_LABELS: dict[PrivacyCategory, str] = {
    "email": "Emails",
    "ipv4": "IP addresses",
    "secret": "Secrets / API keys",
    "password": "Passwords",
    "authorization": "Authorization tokens",
}

REDACTION_PLACEHOLDERS: dict[PrivacyCategory, str] = {
    "email": "[EMAIL_REDACTED]",
    "ipv4": "[IP_REDACTED]",
    "secret": "[SECRET_REDACTED]",
    "password": "[SECRET_REDACTED]",
    "authorization": "[TOKEN_REDACTED]",
}

_EMAIL_RE = re.compile(
    r"(?i)(?<![A-Z0-9._%+-])[A-Z0-9_%+-]+(?:\.[A-Z0-9_%+-]+)*"
    r"@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)*"
    r"\.[A-Z]{2,}(?![A-Z0-9.-])"
)
_IPV4_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_VALUE_PATTERN = r'(?:"[^"\r\n]+"|\'[^\'\r\n]+\'|[^\s,;]+)'
_PASSWORD_ASSIGNMENT_RE = re.compile(
    rf"(?i)\b(?:[A-Z0-9]+[_-])*(?:password|passwd|pwd)\b\s*[:=]\s*(?P<value>{_VALUE_PATTERN})"
)
_SECRET_ASSIGNMENT_RE = re.compile(
    rf"(?i)\b(?:[A-Z0-9]+[_-])*(?:"
    r"aws[_-]?secret[_-]?access[_-]?key|"
    r"api[_-]?key|"
    r"secret(?:[_-]?key)?|"
    r"access[_-]?token|"
    r"refresh[_-]?token|"
    r"client[_-]?secret|"
    r"private[_-]?key|"
    r"auth[_-]?token|"
    r"token"
    rf")\b\s*[:=]\s*(?P<value>{_VALUE_PATTERN})"
)
_AUTHORIZATION_HEADER_RE = re.compile(
    r"(?i)\bAuthorization\s*:\s*(?P<value>(?:Bearer|Basic|Token)\s+[^\s,;]+)"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9_]{20,}\b"
    r"|\bxox[baprs]-[A-Za-z0-9-]{10,}\b"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_LOG_EXTENSIONS = frozenset(
    {".log", ".txt", ".out", ".trace", ".json", ".jsonl", ".ndjson"}
)
_REDACTION_PRIORITY: dict[PrivacyCategory, int] = {
    "ipv4": 1,
    "email": 2,
    "secret": 3,
    "password": 4,
    "authorization": 5,
}


@dataclass(frozen=True, slots=True)
class PrivacyMatch:
    """A match location and classification without retaining its value."""

    category: PrivacyCategory
    start: int
    end: int
    line_number: int
    start_column: int
    end_column: int
    confidence: Literal["high", "medium"]
    detection_type: str

    @property
    def redacted_preview(self) -> str:
        return REDACTION_PLACEHOLDERS[self.category]


def scan_log_text(text: str) -> list[PrivacyMatch]:
    """Find supported patterns and return locations without source values."""
    candidates: list[tuple[PrivacyCategory, int, int, str, Literal["high", "medium"]]] = []

    def add(
        category: PrivacyCategory,
        start: int,
        end: int,
        detection_type: str,
        confidence: Literal["high", "medium"],
    ) -> None:
        if start < end:
            candidates.append((category, start, end, detection_type, confidence))

    for match in _EMAIL_RE.finditer(text):
        add("email", *match.span(), "email_pattern", "high")

    for match in _IPV4_RE.finditer(text):
        try:
            ipaddress.IPv4Address(match.group())
        except ipaddress.AddressValueError:
            continue
        add("ipv4", *match.span(), "validated_ipv4_pattern", "high")

    for match in _PASSWORD_ASSIGNMENT_RE.finditer(text):
        add("password", *match.span("value"), "password_assignment", "medium")

    for match in _SECRET_ASSIGNMENT_RE.finditer(text):
        add("secret", *match.span("value"), "credential_assignment", "medium")

    authorization_spans: list[tuple[int, int]] = []
    for match in _AUTHORIZATION_HEADER_RE.finditer(text):
        span = match.span("value")
        authorization_spans.append(span)
        add("authorization", *span, "authorization_header", "high")

    for match in _BEARER_RE.finditer(text):
        span = match.span()
        if any(start <= span[0] and span[1] <= end for start, end in authorization_spans):
            continue
        add("authorization", *span, "bearer_token", "high")

    for match in _KNOWN_TOKEN_RE.finditer(text):
        add("secret", *match.span(), "known_token_format", "high")

    unique: dict[
        tuple[PrivacyCategory, int, int],
        tuple[PrivacyCategory, int, int, str, Literal["high", "medium"]],
    ] = {}
    for candidate in candidates:
        category, start, end, _, _ = candidate
        key = (category, start, end)
        current = unique.get(key)
        if current is None or candidate[4] == "high":
            unique[key] = candidate

    deduplicated = list(unique.values())
    assignments = [
        item
        for item in deduplicated
        if item[3] in {"credential_assignment", "password_assignment"}
    ]
    deduplicated = [
        item
        for item in deduplicated
        if not (
            item[3] == "known_token_format"
            and any(
                start <= item[1] and item[2] <= end
                for category, start, end, _, _ in assignments
                if category == item[0]
            )
        )
    ]

    line_starts = [0]
    line_starts.extend(match.end() for match in re.finditer("\n", text))
    results: list[PrivacyMatch] = []
    for category, start, end, detection_type, confidence in sorted(
        deduplicated,
        key=lambda item: (item[1], item[2], item[0]),
    ):
        line_index = bisect_right(line_starts, start) - 1
        line_start = line_starts[line_index]
        results.append(
            PrivacyMatch(
                category=category,
                start=start,
                end=end,
                line_number=line_index + 1,
                start_column=start - line_start,
                end_column=end - line_start,
                confidence=confidence,
                detection_type=detection_type,
            )
        )
    return results


def redact_log_text(
    text: str,
    matches: list[PrivacyMatch],
    categories: set[PrivacyCategory],
) -> str:
    """Replace selected overlapping spans without changing other source text."""
    selected_matches = [match for match in matches if match.category in categories]
    if not selected_matches:
        return text

    spans: list[tuple[int, int, set[PrivacyCategory]]] = []
    for match in selected_matches:
        if spans and match.start < spans[-1][1]:
            start, end, span_categories = spans[-1]
            span_categories.add(match.category)
            spans[-1] = (start, max(end, match.end), span_categories)
        else:
            spans.append((match.start, match.end, {match.category}))

    parts: list[str] = []
    cursor = 0
    for start, end, span_categories in spans:
        parts.append(text[cursor:start])
        category = max(span_categories, key=_REDACTION_PRIORITY.__getitem__)
        parts.append(REDACTION_PLACEHOLDERS[category])
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)

"""API-level validation for the stateless privacy workflow."""

import json
import logging

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services import privacy_scanner

_SCAN_URL = "/api/v1/privacy/scan"
_REDACT_URL = "/api/v1/privacy/redact"
_ALL_CATEGORIES_LOG = (
    "email=user@example.com\n"
    "ip=192.168.1.10\n"
    "API_KEY=secret-value\n"
    "password=hunter2\n"
    "Authorization: Bearer bearer-value\n"
)


@pytest.mark.anyio
async def test_scan_response_contains_safe_metadata_only() -> None:
    original = "user@example.com API_KEY=top-secret-value"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            _SCAN_URL,
            content=original,
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "X-File-Name": "diagnostic.log",
            },
        )

    assert response.status_code == 200
    body = response.json()
    serialized = json.dumps(body)
    assert body["match_count"] == 2
    assert body["affected_line_count"] == 1
    assert body["scan_status"] == "completed"
    assert all("count" in category for category in body["category_counts"])
    assert "[EMAIL_REDACTED]" in serialized
    assert "user@example.com" not in serialized
    assert "top-secret-value" not in serialized


@pytest.mark.anyio
async def test_redact_endpoint_returns_sanitized_download_without_mutating_input() -> None:
    original = "user@example.com API_KEY=top-secret-value\n"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            f"{_REDACT_URL}?categories=email,secret",
            content=original,
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "X-File-Name": "diagnostic.log",
            },
        )

    assert response.status_code == 200
    assert response.content.decode() == "[EMAIL_REDACTED] API_KEY=[SECRET_REDACTED]\n"
    assert "diagnostic.redacted.log" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    assert original == "user@example.com API_KEY=top-secret-value\n"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "categories=email",
            (
                "email=[EMAIL_REDACTED]\n"
                "ip=192.168.1.10\n"
                "API_KEY=secret-value\n"
                "password=hunter2\n"
                "Authorization: Bearer bearer-value\n"
            ),
        ),
        (
            "categories=ipv4",
            (
                "email=user@example.com\n"
                "ip=[IP_REDACTED]\n"
                "API_KEY=secret-value\n"
                "password=hunter2\n"
                "Authorization: Bearer bearer-value\n"
            ),
        ),
        (
            "categories=secret",
            (
                "email=user@example.com\n"
                "ip=192.168.1.10\n"
                "API_KEY=[SECRET_REDACTED]\n"
                "password=hunter2\n"
                "Authorization: Bearer bearer-value\n"
            ),
        ),
        (
            "categories=password",
            (
                "email=user@example.com\n"
                "ip=192.168.1.10\n"
                "API_KEY=secret-value\n"
                "password=[SECRET_REDACTED]\n"
                "Authorization: Bearer bearer-value\n"
            ),
        ),
        (
            "categories=email,ipv4",
            (
                "email=[EMAIL_REDACTED]\n"
                "ip=[IP_REDACTED]\n"
                "API_KEY=secret-value\n"
                "password=hunter2\n"
                "Authorization: Bearer bearer-value\n"
            ),
        ),
        (
            "categories=email,ipv4,secret,password,authorization",
            (
                "email=[EMAIL_REDACTED]\n"
                "ip=[IP_REDACTED]\n"
                "API_KEY=[SECRET_REDACTED]\n"
                "password=[SECRET_REDACTED]\n"
                "Authorization: [TOKEN_REDACTED]\n"
            ),
        ),
        ("categories=", None),
        (None, None),
    ],
)
async def test_redaction_respects_exact_selected_categories(
    query: str | None,
    expected: str | None,
) -> None:
    url = _REDACT_URL if query is None else f"{_REDACT_URL}?{query}"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            url,
            content=_ALL_CATEGORIES_LOG,
            headers={"X-File-Name": "diagnostic.log"},
        )

    if expected is None:
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_privacy_categories"
    else:
        assert response.status_code == 200
        assert response.content.decode() == expected


@pytest.mark.anyio
async def test_redaction_debug_log_contains_only_selected_category_names(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="app.api.v1.privacy")
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            f"{_REDACT_URL}?categories=email,ipv4",
            content=_ALL_CATEGORIES_LOG,
            headers={"X-File-Name": "diagnostic.log"},
        )

    assert response.status_code == 200
    category_log = "Privacy redaction category IDs: ['email', 'ipv4']"
    assert category_log in caplog.text
    assert "user@example.com" not in caplog.text
    assert "secret-value" not in caplog.text
    assert "hunter2" not in caplog.text
    assert "bearer-value" not in caplog.text


@pytest.mark.anyio
async def test_upload_validation_rejects_empty_invalid_and_unsupported_files() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        empty = await client.post(
            _SCAN_URL,
            content=b"",
            headers={"X-File-Name": "empty.log"},
        )
        invalid_encoding = await client.post(
            _SCAN_URL,
            content=b"\xff",
            headers={"X-File-Name": "invalid.log"},
        )
        unsupported = await client.post(
            _SCAN_URL,
            content=b"not a log",
            headers={"X-File-Name": "payload.exe"},
        )

    assert empty.status_code == 422
    assert empty.json()["code"] == "empty_upload"
    assert invalid_encoding.status_code == 422
    assert invalid_encoding.json()["code"] == "invalid_log_encoding"
    assert unsupported.status_code == 415
    assert unsupported.json()["code"] == "unsupported_log_file_type"


@pytest.mark.anyio
async def test_upload_size_limit_and_redaction_categories_are_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(privacy_scanner, "MAX_UPLOAD_BYTES", 8)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        oversized = await client.post(
            _SCAN_URL,
            content=b"123456789",
            headers={"X-File-Name": "large.log"},
        )
        invalid_category = await client.post(
            f"{_REDACT_URL}?categories=unknown",
            content=b"safe",
            headers={"X-File-Name": "diagnostic.log"},
        )
        empty_categories = await client.post(
            _REDACT_URL,
            content=b"safe",
            headers={"X-File-Name": "diagnostic.log"},
        )

    assert oversized.status_code == 413
    assert oversized.json()["code"] == "upload_too_large"
    assert invalid_category.status_code == 422
    assert invalid_category.json()["code"] == "invalid_privacy_categories"
    assert empty_categories.status_code == 422


@pytest.mark.anyio
async def test_filename_path_components_are_not_reflected_in_download_path() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            f"{_REDACT_URL}?categories=email",
            content="user@example.com",
            headers={
                "X-File-Name": "..%2Ffolder%2Fdiagnostic.log",
                "Content-Type": "text/plain",
            },
        )

    assert response.status_code == 200
    assert "diagnostic.redacted.log" in response.headers["content-disposition"]
    assert "folder" not in response.headers["content-disposition"]

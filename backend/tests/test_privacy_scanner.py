"""Focused tests for privacy-pattern scanning and redaction."""

from app.services.privacy_scanner import redact_log_text, scan_log_text


def test_detects_supported_categories_without_retaining_values() -> None:
    text = (
        "contact user@example.com from 192.168.1.10 API_KEY=abc123 "
        "password=hunter2\n"
        "Authorization: Bearer token123\n"
    )

    matches = scan_log_text(text)

    assert [match.category for match in matches] == [
        "email",
        "ipv4",
        "secret",
        "password",
        "authorization",
    ]
    assert [match.line_number for match in matches] == [1, 1, 1, 1, 2]
    assert [match.confidence for match in matches] == [
        "high",
        "high",
        "medium",
        "medium",
        "high",
    ]
    assert all(
        sensitive_value not in repr(matches)
        for sensitive_value in (
            "user@example.com",
            "192.168.1.10",
            "abc123",
            "hunter2",
            "token123",
        )
    )


def test_validates_ipv4_and_ignores_ordinary_words_and_numbers() -> None:
    matches = scan_log_text(
        "bad address 999.1.1.1; version=1234; password is optional; no token value "
        "bad..address@example.com .leading@example.com name@-invalid.example"
    )

    assert matches == []


def test_detects_multiple_matches_on_one_line() -> None:
    matches = scan_log_text("a@example.com b@example.org")

    assert [match.category for match in matches] == ["email", "email"]
    assert [match.start_column for match in matches] == [0, 14]


def test_deduplicates_overlapping_authorization_and_known_secret_patterns() -> None:
    aws_key = "AKIA1234567890ABCDEF"
    text = f"Authorization: Bearer opaque-token API_KEY={aws_key}"

    matches = scan_log_text(text)

    assert [(match.category, match.detection_type) for match in matches] == [
        ("authorization", "authorization_header"),
        ("secret", "known_token_format"),
    ]


def test_redacts_only_selected_categories_and_preserves_line_endings() -> None:
    original = "email=user@example.com\r\nhost=192.168.1.10\r\n"
    matches = scan_log_text(original)

    email_only = redact_log_text(original, matches, {"email"})
    all_selected = redact_log_text(original, matches, {"email", "ipv4"})

    assert email_only == "email=[EMAIL_REDACTED]\r\nhost=192.168.1.10\r\n"
    assert all_selected == (
        "email=[EMAIL_REDACTED]\r\nhost=[IP_REDACTED]\r\n"
    )
    assert original == "email=user@example.com\r\nhost=192.168.1.10\r\n"


def test_redaction_handles_overlapping_secret_and_email_spans() -> None:
    original = "API_KEY=user@example.com"
    matches = scan_log_text(original)

    redacted = redact_log_text(original, matches, {"secret", "email"})

    assert redacted == "API_KEY=[SECRET_REDACTED]"
    assert "user@example.com" not in redacted
    assert redact_log_text(original, matches, {"email"}) == "API_KEY=[EMAIL_REDACTED]"


def test_redaction_with_no_selected_categories_preserves_source() -> None:
    original = "user@example.com 192.168.1.10 API_KEY=secret-value"
    matches = scan_log_text(original)

    assert redact_log_text(original, matches, set()) == original

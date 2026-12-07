"""Conservative, loss-aware message cleaning and normalization for HDFS v1."""

import re
from dataclasses import dataclass

from log_cluster.parsing.hdfs import ParsedHdfsRecord

NORMALIZER_VERSION = "hdfs_normalizer_v1"

_BLOCK_ID = re.compile(r"\bblk_-?\d+\b", re.IGNORECASE)
_JOB_ID = re.compile(r"\bjob_[0-9]{6,}_[0-9]+\b", re.IGNORECASE)
_IP_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
_IP_ENDPOINT = re.compile(
    rf"(?<![\w./])"
    rf"(?P<slash>/)?"
    rf"(?P<ip>{_IP_OCTET}\.{_IP_OCTET}\.{_IP_OCTET}\.{_IP_OCTET})"
    rf"(?P<port>:\d{{1,5}}(?!\d))?"
    rf"(?![\w.])"
)


@dataclass(frozen=True, slots=True)
class NormalizationRuleCounts:
    """Number of recognized token occurrences replaced in one message."""

    block_ids: int = 0
    ip_addresses: int = 0
    endpoint_ports: int = 0
    job_ids: int = 0


@dataclass(frozen=True, slots=True)
class IpEndpointToken:
    """IPv4 token and optional attached port found by the shared endpoint matcher."""

    address: str
    port: str | None
    leading_slash: bool
    raw_token: str
    start: int
    end: int
    suffix: str


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    """Original, cleaned, and normalized message representations."""

    original_message: str
    cleaned_message: str
    normalized_message: str
    rule_counts: NormalizationRuleCounts
    ip_endpoints: tuple[IpEndpointToken, ...]


def clean_message(message: str) -> str:
    """Remove only surrounding whitespace and line endings; preserve inner text."""
    return message.strip(" \t\r\n")


def normalize_message(message: str | ParsedHdfsRecord) -> NormalizationResult:
    """Return separate message views without mutating a parsed record or input string."""
    original_message = message.message if isinstance(message, ParsedHdfsRecord) else message
    cleaned_message = clean_message(original_message)
    endpoints = tuple(_extract_endpoint(match) for match in _IP_ENDPOINT.finditer(cleaned_message))
    normalized = cleaned_message
    for endpoint in reversed(endpoints):
        replacement = f"{'/' if endpoint.leading_slash else ''}<IP>"
        if endpoint.port is not None:
            replacement += ":<PORT>"
        else:
            replacement += endpoint.suffix
        normalized = normalized[: endpoint.start] + replacement + normalized[endpoint.end :]

    normalized, job_count = _JOB_ID.subn("<JOB_ID>", normalized)
    normalized, block_count = _BLOCK_ID.subn("<BLOCK_ID>", normalized)
    port_count = sum(endpoint.port is not None for endpoint in endpoints)

    return NormalizationResult(
        original_message=original_message,
        cleaned_message=cleaned_message,
        normalized_message=normalized,
        rule_counts=NormalizationRuleCounts(
            block_ids=block_count,
            ip_addresses=len(endpoints),
            endpoint_ports=port_count,
            job_ids=job_count,
        ),
        ip_endpoints=endpoints,
    )


def _extract_endpoint(match: re.Match[str]) -> IpEndpointToken:
    raw_port = match.group("port")
    port_digits = raw_port[1:] if raw_port is not None else None
    port = (
        port_digits
        if port_digits is not None and 0 <= int(port_digits) <= 65535
        else None
    )
    suffix = raw_port if raw_port is not None and port is None else ""
    return IpEndpointToken(
        address=match.group("ip"),
        port=port,
        leading_slash=match.group("slash") is not None,
        raw_token=match.group(0),
        start=match.start(),
        end=match.end(),
        suffix=suffix,
    )

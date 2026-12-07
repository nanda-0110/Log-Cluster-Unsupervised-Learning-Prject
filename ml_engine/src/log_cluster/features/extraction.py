"""Versioned structured feature extraction for parsed HDFS v1 records."""

import re
from dataclasses import dataclass
from typing import Literal

from log_cluster.parsing.hdfs import ParsedHdfsRecord
from log_cluster.preprocessing.normalization import IpEndpointToken, normalize_message

FEATURE_SCHEMA_VERSION = "hdfs_v1_features_v1"

EventCategory = Literal[
    "block_reception",
    "block_deletion",
    "block_allocation",
    "block_verification",
    "block_storage_update",
    "block_offset_update",
    "packet_response",
    "packet_handling",
    "data_transfer",
    "replication",
    "other_unclassified",
]

_SIZE_VALUE = re.compile(r"\bsize (?P<value>\d+)\b")
_OFFSET_CHANGE = re.compile(
    r"^Changing block file offset of block \S+ from (?P<old>\d+) "
    r"to (?P<new>\d+) meta file offset to (?P<meta>\d+)$"
)
_TIMEOUT_VALUE = re.compile(r"\b(?P<value>\d+) millis timeout left\b")
_RESPONDER_VALUE = re.compile(
    r"^PacketResponder\s+(?:blk_-?\d+\s+)?(?P<value>\d+)\s+(?:for block|Exception)\b"
)
_ENDPOINT_CONTEXT = re.compile(
    r"(?:\b(?P<label>src|dest|local|remote|from|to|on|datanode\(s\)))"
    r"\s*[:=]?\s*$",
    re.IGNORECASE,
)
_DATA_TRANSFER_PREFIXES = (
    ("<IP>:<PORT> Served block ", "Served block"),
    ("<IP>:<PORT>:Transmitted block ", "Transmitted block"),
    (
        "<IP>:<PORT> Starting thread to transfer block ",
        "Starting thread to transfer block",
    ),
    ("<IP>:<PORT>:Got exception while serving ", "Got exception while serving"),
    ("<IP>:<PORT>:Failed to transfer ", "Failed to transfer"),
)


@dataclass(frozen=True, slots=True)
class SourceFields:
    line_number: int
    raw_line: str


@dataclass(frozen=True, slots=True)
class ParsedFields:
    date_token: str
    time_token: str
    timestamp_text: str
    integer_field: str
    severity: str
    logger: str
    block_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MessageTextFields:
    original_message: str
    cleaned_message: str
    normalized_message: str


@dataclass(frozen=True, slots=True)
class EndpointFeature:
    address: str
    port: str | None
    context_label: str | None
    leading_slash: bool
    raw_token: str


@dataclass(frozen=True, slots=True)
class NumericAttribute:
    name: str
    value: int
    raw_value: str
    unit: str | None
    context: str


@dataclass(frozen=True, slots=True)
class CategoricalFeatures:
    event_category: EventCategory
    operation_name: str | None
    responder_token: str | None


@dataclass(frozen=True, slots=True)
class NumericFeatures:
    message_character_length: int
    whitespace_token_count: int
    block_id_count: int
    ip_endpoint_count: int
    numeric_attributes: tuple[NumericAttribute, ...]


@dataclass(frozen=True, slots=True)
class OptionalAttributes:
    ip_endpoints: tuple[EndpointFeature, ...]


@dataclass(frozen=True, slots=True)
class HdfsFeatureRecord:
    schema_version: str
    source: SourceFields
    parsed: ParsedFields
    text: MessageTextFields
    categorical: CategoricalFeatures
    numeric: NumericFeatures
    optional: OptionalAttributes


def extract_hdfs_features(record: ParsedHdfsRecord) -> HdfsFeatureRecord:
    """Extract versioned features without changing the parsed record or its message."""
    if not isinstance(record, ParsedHdfsRecord):
        raise TypeError("Feature extraction requires a successfully parsed HDFS v1 record.")

    normalized = normalize_message(record)
    endpoints = tuple(
        _endpoint_feature(endpoint, normalized.cleaned_message)
        for endpoint in normalized.ip_endpoints
    )
    event_category, operation_name = _classify_event(normalized.normalized_message)
    responder_match = _RESPONDER_VALUE.match(record.message)
    responder_token = responder_match.group("value") if responder_match else None
    message_token_count = len(normalized.cleaned_message.split())

    return HdfsFeatureRecord(
        schema_version=FEATURE_SCHEMA_VERSION,
        source=SourceFields(
            line_number=record.line_number,
            raw_line=record.raw_line,
        ),
        parsed=ParsedFields(
            date_token=record.date_token,
            time_token=record.time_token,
            timestamp_text=record.timestamp_text,
            integer_field=record.integer_field,
            severity=record.severity,
            logger=record.logger,
            block_ids=record.block_ids,
        ),
        text=MessageTextFields(
            original_message=normalized.original_message,
            cleaned_message=normalized.cleaned_message,
            normalized_message=normalized.normalized_message,
        ),
        categorical=CategoricalFeatures(
            event_category=event_category,
            operation_name=operation_name,
            responder_token=responder_token,
        ),
        numeric=NumericFeatures(
            message_character_length=len(record.message),
            whitespace_token_count=message_token_count,
            block_id_count=len(record.block_ids),
            ip_endpoint_count=len(endpoints),
            numeric_attributes=_numeric_attributes(record.message),
        ),
        optional=OptionalAttributes(ip_endpoints=endpoints),
    )


def _endpoint_feature(
    endpoint: IpEndpointToken,
    cleaned_message: str,
) -> EndpointFeature:
    prefix = cleaned_message[: endpoint.start]
    context_match = _ENDPOINT_CONTEXT.search(prefix)
    return EndpointFeature(
        address=endpoint.address,
        port=endpoint.port,
        context_label=context_match.group("label").lower() if context_match else None,
        leading_slash=endpoint.leading_slash,
        raw_token=endpoint.raw_token,
    )


def _numeric_attributes(message: str) -> tuple[NumericAttribute, ...]:
    attributes: list[tuple[int, NumericAttribute]] = []
    for match in _SIZE_VALUE.finditer(message):
        raw_value = match.group("value")
        attributes.append(
            (
                match.start(),
                NumericAttribute(
                    name="size_value",
                    value=int(raw_value),
                    raw_value=raw_value,
                    unit=None,
                    context="size",
                ),
            )
        )

    offset_match = _OFFSET_CHANGE.match(message)
    if offset_match is not None:
        for field_name, group_name, context in (
            ("block_file_offset_old", "old", "from"),
            ("block_file_offset_new", "new", "to"),
            ("meta_file_offset", "meta", "meta file offset to"),
        ):
            raw_value = offset_match.group(group_name)
            attributes.append(
                (
                    offset_match.start(group_name),
                    NumericAttribute(
                        name=field_name,
                        value=int(raw_value),
                        raw_value=raw_value,
                        unit=None,
                        context=context,
                    ),
                )
            )

    for match in _TIMEOUT_VALUE.finditer(message):
        raw_value = match.group("value")
        attributes.append(
            (
                match.start("value"),
                NumericAttribute(
                    name="timeout_remaining",
                    value=int(raw_value),
                    raw_value=raw_value,
                    unit="millis",
                    context="millis timeout left",
                ),
            )
        )

    attributes.sort(key=lambda item: item[0])
    return tuple(attribute for _, attribute in attributes)


def _classify_event(message: str) -> tuple[EventCategory, str | None]:
    if message.startswith("BLOCK* NameSystem.allocateBlock:"):
        return "block_allocation", "NameSystem.allocateBlock"
    if message.startswith("BLOCK* NameSystem.delete:"):
        return "block_deletion", "NameSystem.delete"
    if message.startswith("Unexpected error trying to delete block "):
        return "block_deletion", "Unexpected error trying to delete block"
    if message.startswith("Deleting block "):
        return "block_deletion", "Deleting block"
    if message.startswith("BLOCK* NameSystem.addStoredBlock:"):
        return "block_storage_update", "NameSystem.addStoredBlock"
    if message.startswith("Changing block file offset of block "):
        return "block_offset_update", "Changing block file offset"
    if message.startswith("Verification succeeded for "):
        return "block_verification", "Verification succeeded"
    if message.startswith("PacketResponder "):
        return "packet_response", "PacketResponder"
    if message.startswith("Receiving empty packet for block "):
        return "packet_handling", "Receiving empty packet"
    if message.startswith("Receiving block "):
        return "block_reception", "Receiving block"
    if message.startswith("Received block "):
        return "block_reception", "Received block"
    if message.startswith("BLOCK* ask ") and " to replicate " in message:
        return "replication", "replicate"
    if message.startswith("PendingReplicationMonitor timed out block "):
        return "replication", "timed out block"
    for prefix, operation_name in _DATA_TRANSFER_PREFIXES:
        if message.startswith(prefix):
            return "data_transfer", operation_name
    if message.startswith("writeBlock "):
        return "data_transfer", "writeBlock"
    if message.startswith("Exception in receiveBlock "):
        return "data_transfer", "receiveBlock"
    return "other_unclassified", None

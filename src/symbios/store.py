"""Local, append-only v1 event store (no network or third-party dependencies).

append(envelope) returns the stable event ID. Omit seq to allocate it atomically;
an explicit seq must equal the next session sequence (useful for ordered import).
All other envelope fields are required, including nullable fields. replay() returns
detached dictionaries ordered by session UUID/sequence, or sequence for a session.
export_jsonl() writes those exact envelopes to a caller-owned UTF-8 text stream;
it does not infer metrics or turn missing observations into zero.

Payload field spellings below make the prose v1 contract concrete. Additional
JSON payload fields preserve provenance. task_presented has no prescribed payload
schema yet. configuration and status are the session-start/end payload fields.
Configuration requires participant_id (pseudonymous or synthetic), integer seed,
task_set_version, condition_assignment and data_mode (consent may be recorded as
additional provenance). UUIDs use canonical lowercase hyphenated spelling so
alternate representations cannot bypass ID/reference uniqueness.
Outcome evidence.source is machine-verified, self-reported or annotated; this
records provenance, not a store-side judgment of correctness. Empty attempt
candidates are preserved as observed failed/empty submissions. Task-scoped
corrections and confirmations require task_id; typed context links preserve it.
New envelopes are limited to 1 MiB of compact UTF-8 JSON and 32 container levels
to bound untrusted input. Existing records remain readable without rewriting.
An assistance payload with model_backed=true requires model_id; callers must
declare model use (a non-null model_id also records it). Cross-session references
are rejected until an approved scope/authorization contract exists. No lifecycle
state machine or policy-context filtering is implied by this storage API.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TextIO
from uuid import UUID

from .migrations import STATEMENTS, V2_STATEMENTS, VERSION, schema_matches


class ValidationError(ValueError):
    """An envelope violates the v1 contract; nothing was appended."""


ACTORS = {"human", "ai", "system"}
EVENT_TYPES = {
    "session_started", "task_presented", "prediction", "attempt", "assistance",
    "correction", "context_confirmed", "context_revoked", "outcome", "session_ended",
}
TASK_EVENTS = {"task_presented", "prediction", "attempt", "assistance", "outcome"}
FIELDS = {
    "event_id", "session_id", "seq", "timestamp_utc", "schema_version", "actor",
    "event_type", "task_id", "condition", "policy_version", "model_id", "payload",
    "evidence_ids",
}
MAX_ENVELOPE_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 32


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValidationError(message)


def _text(value: Any, field: str) -> None:
    _require(isinstance(value, str) and bool(value.strip()), f"{field} must be nonempty text")


def _uuid(value: Any, field: str) -> None:
    _text(value, field)
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError) as exc:
        raise ValidationError(f"{field} must be a UUID") from exc
    _require(str(parsed) == value, f"{field} must be a canonical lowercase UUID")


def _number(value: Any, field: str, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    _require(type(value) in (int, float), f"{field} must be a number")
    _require(value >= 0 and (type(value) is int or math.isfinite(value)),
             f"{field} must be finite and nonnegative")


def _json(value: Any, depth: int = 0) -> int:
    """Reject lossy Python-to-JSON coercions, non-finite values and invalid UTF-8."""
    size = 0
    if type(value) is dict:
        _require(depth < MAX_JSON_DEPTH, "JSON nesting exceeds limit")
        for key, child in value.items():
            _require(type(key) is str, "JSON object keys must be strings")
            size += _json(key, depth + 1) + _json(child, depth + 1) + 2
            _require(size <= MAX_ENVELOPE_BYTES, "envelope exceeds size limit")
    elif type(value) is list:
        _require(depth < MAX_JSON_DEPTH, "JSON nesting exceeds limit")
        for child in value:
            size += _json(child, depth + 1) + 1
            _require(size <= MAX_ENVELOPE_BYTES, "envelope exceeds size limit")
    elif type(value) is str:
        _require(len(value) <= MAX_ENVELOPE_BYTES, "envelope exceeds size limit")
        size = len(value.encode("utf-8"))
    else:
        _require(value is None or type(value) in (bool, int, float), "value is not JSON")
        if type(value) is float:
            _require(math.isfinite(value), "JSON numbers must be finite")
        size = len(str(value))
    _require(size <= MAX_ENVELOPE_BYTES, "envelope exceeds size limit")
    return size


def _serialize(event: dict[str, Any]) -> str:
    encoded = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    _require(len(encoded.encode("utf-8")) <= MAX_ENVELOPE_BYTES, "envelope exceeds size limit")
    return encoded


def _validate(event: dict[str, Any]) -> None:
    _require(set(event) == FIELDS, "envelope fields must match schema v1")
    for field in ("event_id", "session_id"):
        _uuid(event[field], field)
    _require(type(event["seq"]) is int and 1 <= event["seq"] <= 2**63 - 1,
             "seq must be a positive SQLite integer")
    _require(type(event["schema_version"]) is int and event["schema_version"] == 1,
             "schema_version must be 1")
    for field, choices in (
        ("actor", ACTORS), ("event_type", EVENT_TYPES),
        ("condition", {"baseline", "adaptive", "unaided", "ai_only"}),
    ):
        _require(isinstance(event[field], str) and event[field] in choices,
                 f"invalid {field}")
    stamp = event["timestamp_utc"]
    _text(stamp, "timestamp_utc")
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError as exc:
        raise ValidationError("timestamp_utc must be ISO 8601 UTC") from exc
    _require("T" in stamp and parsed.utcoffset() == timedelta(0),
             "timestamp_utc must be ISO 8601 UTC")
    kind = event["event_type"]
    for field in ("task_id", "policy_version", "model_id"):
        if event[field] is not None:
            _text(event[field], field)
    if kind in TASK_EVENTS:
        _text(event["task_id"], "task_id")
    payload = event["payload"]
    _require(type(payload) is dict, "payload must be a JSON object")
    evidence = event["evidence_ids"]
    _require(type(evidence) is list, "evidence_ids must be an array")
    for ref in evidence:
        _uuid(ref, "evidence ID")
    _require(len(evidence) == len(set(evidence)), "duplicate evidence IDs")
    required = {
        "session_started": {"configuration"}, "session_ended": {"status"},
        "task_presented": set(), "prediction": {"target", "probability"},
        "attempt": {"candidate", "attempt_index", "elapsed_ms"},
        "assistance": {"type", "prompt_level", "text"},
        "correction": {"scope", "fact", "source", "status"},
        "context_confirmed": {"correction_event_id", "confirming_actor", "scope", "fact"},
        "context_revoked": {"confirmed_event_id", "reason"},
        "outcome": {"correct", "error_class", "scorer_version", "elapsed_ms", "phase", "evidence"},
    }[kind]
    _require(required <= payload.keys(), f"missing {kind} payload fields")
    for field in required & {
        "target", "scope", "fact", "source", "status", "reason", "scorer_version",
    }:
        _text(payload[field], field)
    if "elapsed_ms" in required:
        _number(payload["elapsed_ms"], "elapsed_ms", nullable=True)
    if kind in ("correction", "context_confirmed") and payload["scope"] == "task":
        _text(event["task_id"], "task_id")
    if kind == "session_started":
        config = payload["configuration"]
        _require(type(config) is dict, "configuration must be an object")
        for field in ("participant_id", "task_set_version", "condition_assignment", "data_mode"):
            _text(config.get(field), f"configuration.{field}")
        _require(type(config.get("seed")) is int, "configuration.seed must be an integer")
    elif kind == "prediction":
        _number(payload["probability"], "probability")
        _require(payload["probability"] <= 1, "probability must be <= 1")
    elif kind == "attempt":
        _require(isinstance(payload["candidate"], str), "candidate must be a string")
        _require(type(payload["attempt_index"]) is int and payload["attempt_index"] >= 1,
                 "attempt_index must be a positive integer")
    elif kind == "assistance":
        _text(event["policy_version"], "policy_version")
        _require(payload["type"] in ("wait", "clarify", "conceptual_hint", "direct"),
                 "invalid assistance type")
        _require(type(payload["prompt_level"]) is int and 0 <= payload["prompt_level"] <= 3,
                 "prompt_level must be an integer from 0 to 3")
        _require(isinstance(payload["text"], str), "text must be a string")
        _require(type(payload.get("model_backed", False)) is bool, "model_backed must be boolean")
        if payload.get("model_backed", False):
            _text(event["model_id"], "model_id")
    elif kind == "correction":
        _require(payload["status"] == "proposed", "corrections must remain proposed")
    elif kind == "context_confirmed":
        _uuid(payload["correction_event_id"], "correction_event_id")
        _require(payload["confirming_actor"] in ("human", "ai", "system"), "invalid confirming_actor")
    elif kind == "context_revoked":
        _uuid(payload["confirmed_event_id"], "confirmed_event_id")
    elif kind == "outcome":
        _require(payload["correct"] is None or type(payload["correct"]) is bool,
                 "correct must be boolean or null")
        if payload["error_class"] is not None:
            _text(payload["error_class"], "error_class")
        _require(payload["phase"] in ("pre", "training", "post", "transfer", "retention"),
                 "invalid outcome phase")
        _require(type(payload["evidence"]) is dict, "outcome evidence must be an object")
        _require(payload["evidence"].get("source") in ("machine-verified", "self-reported", "annotated"),
                 "evidence.source must be machine-verified, self-reported or annotated")


class EventStore:
    """One connection per instance/thread; concurrent writers serialize in SQLite.

    Lock waiting is bounded by timeout (seconds); SQLite failures propagate.
    SQL constraints guard IDs/sequences and triggers prevent accidental mutation.
    They are not a security boundary against an owner editing the database file.
    """

    def __init__(self, path: str | Path, *, timeout: float = 5.0):
        self._db = sqlite3.connect(str(path), timeout=timeout, isolation_level=None)
        try:
            self._db.execute("BEGIN IMMEDIATE")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, VERSION):
                raise ValidationError(f"unsupported database schema version {version}")
            if version == 0:
                _require(self._db.execute(
                    "SELECT 1 FROM sqlite_master WHERE substr(name, 1, 7) != 'sqlite_' LIMIT 1"
                ).fetchone() is None, "initialization requires an empty database")
                for statement in STATEMENTS:
                    self._db.execute(statement)
                version = 1
            _require(schema_matches(self._db, version), "event store schema is missing or modified")
            if version == 1:
                for statement in V2_STATEMENTS:
                    self._db.execute(statement)
                # A version assignment is a database write, even when its
                # value is unchanged. Only write it with a real migration so
                # opening a clean current-schema artifact preserves its bytes.
                self._db.execute(f"PRAGMA user_version = {VERSION}")
            self._db.commit()
        except BaseException:
            self._db.rollback()
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def append(self, envelope: dict[str, Any]) -> str:
        """Validate and append one envelope atomically; failures consume no sequence."""
        _require(type(envelope) is dict, "envelope must be an object")
        try:
            _json(envelope)
            event = json.loads(_serialize(envelope))
        except (RecursionError, UnicodeError, ValueError) as exc:
            raise ValidationError(f"invalid JSON envelope: {exc}") from exc
        _uuid(event.get("session_id"), "session_id")
        self._db.execute("BEGIN IMMEDIATE")
        try:
            seq = self._db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE session_id = ?",
                (event["session_id"],),
            ).fetchone()[0]
            event.setdefault("seq", seq)
            _validate(event)
            _require(event["seq"] == seq, "seq must equal the next session sequence")
            self._validate_references(event)
            self._db.execute(
                "INSERT INTO events (event_id, session_id, seq, envelope) VALUES (?, ?, ?, ?)",
                (event["event_id"], event["session_id"], seq,
                 _serialize(event)),
            )
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise ValidationError(f"event conflicts with stored data: {exc}") from exc
        except BaseException:
            self._db.rollback()
            raise
        return event["event_id"]

    def _validate_references(self, event: dict[str, Any]) -> None:
        payload = event["payload"]
        kind = event["event_type"]
        typed = {}
        if kind == "context_confirmed":
            typed[payload["correction_event_id"]] = "correction"
        elif kind == "context_revoked":
            typed[payload["confirmed_event_id"]] = "context_confirmed"
        for ref in set(event["evidence_ids"]) | typed.keys():
            row = self._db.execute("SELECT envelope FROM events WHERE event_id = ?", (ref,)).fetchone()
            _require(row is not None, "reference must identify a prior stored event")
            prior = json.loads(row[0])
            _require(prior["session_id"] == event["session_id"], "cross-session references are not approved")
            _require(prior["seq"] < event["seq"], "reference must precede the event")
            if ref in typed:
                _require(prior["event_type"] == typed[ref], "reference has the wrong event type")
                if prior["payload"]["scope"] == "task":
                    _require(prior["task_id"] == event["task_id"], "context reference task mismatch")
                if kind == "context_confirmed":
                    _require(prior["payload"]["scope"] == payload["scope"], "confirmation scope mismatch")
        if kind == "prediction":
            rows = self._db.execute("SELECT envelope FROM events WHERE session_id = ?", (event["session_id"],))
            for row in rows:
                prior = json.loads(row[0])
                _require(not (prior["event_type"] == "outcome" and prior["task_id"] == event["task_id"]),
                         "prediction must be made before outcome")

    def replay(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """Read an ordered snapshot. No stored objects are exposed for mutation."""
        if session_id is None:
            rows = self._db.execute("SELECT envelope FROM events ORDER BY session_id, seq")
        else:
            _uuid(session_id, "session_id")
            rows = self._db.execute(
                "SELECT envelope FROM events WHERE session_id = ? ORDER BY seq", (session_id,),
            )
        return [json.loads(row[0]) for row in rows]

    def export_jsonl(self, destination: TextIO, session_id: str | None = None) -> int:
        """Write a deterministic snapshot; return count. Stream errors propagate."""
        events = self.replay(session_id)
        for event in events:
            destination.write(json.dumps(event, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":"), allow_nan=False) + "\n")
        return len(events)

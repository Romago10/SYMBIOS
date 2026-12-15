"""Synthetic-only contract and SQLite integration tests; no network required."""

import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import UUID

import pytest

from symbios.store import EventStore, ValidationError


def uid(number):
    return str(UUID(int=number))


PAYLOADS = {
    "session_started": {"configuration": {"participant_id": "synthetic", "seed": 0,
        "task_set_version": "synthetic-v1", "condition_assignment": "baseline", "data_mode": "synthetic"}},
    "task_presented": {"prompt": "Synthetic task"},
    "prediction": {"target": "correct", "probability": 0.5},
    "attempt": {"candidate": "SELECT NULL", "attempt_index": 1, "elapsed_ms": None},
    "assistance": {"type": "conceptual_hint", "prompt_level": 1, "text": "Synthetic hint"},
    "correction": {"scope": "task", "fact": "synthetic fact", "source": "synthetic", "status": "proposed"},
    "context_confirmed": {"correction_event_id": uid(1), "confirming_actor": "human", "scope": "task", "fact": "synthetic fact"},
    "context_revoked": {"confirmed_event_id": uid(2), "reason": "synthetic revocation"},
    "outcome": {"correct": None, "error_class": None, "scorer_version": "synthetic-v1",
        "elapsed_ms": None, "phase": "post", "evidence": {"source": "machine-verified", "missing_reason": "not observed"}},
    "session_ended": {"status": "incomplete"},
}


def event(number=1, kind="attempt", session=1000):
    return {"event_id": uid(number), "session_id": uid(session),
        "timestamp_utc": "2026-01-01T00:00:00Z", "schema_version": 1,
        "actor": "system", "event_type": kind, "task_id": "synthetic-task",
        "condition": "baseline", "policy_version": "synthetic-v1" if kind == "assistance" else None,
        "model_id": None, "payload": deepcopy(PAYLOADS[kind]), "evidence_ids": []}


@pytest.fixture
def store(tmp_path):
    with EventStore(tmp_path / "events.sqlite") as result:
        yield result


@pytest.mark.parametrize("kind", PAYLOADS)
def test_every_event_type(store, kind):
    if kind in ("context_confirmed", "context_revoked"):
        store.append(event(1, "correction"))
    if kind == "context_revoked":
        store.append(event(2, "context_confirmed"))
    original = event(3, kind)
    assert store.append(original) == uid(3)
    saved = store.replay()[-1]
    assert saved == {**original, "seq": len(store.replay())}
    assert "seq" not in original


def test_persistence_reopen_and_migration(tmp_path):
    path = tmp_path / "events.sqlite"
    with EventStore(path) as store:
        store.append(event())
    with EventStore(path) as store:
        store.append(event(2))
        assert [e["seq"] for e in store.replay()] == [1, 2]
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        db.execute("PRAGMA user_version=2")
    with pytest.raises(ValidationError, match="unsupported"):
        EventStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2


def test_duplicates_gaps_and_rollback(store):
    store.append(event())
    for candidate in (event(), {**event(2), "seq": 1}, {**event(2), "seq": 3}):
        with pytest.raises(ValidationError):
            store.append(candidate)
    store.append({**event(2), "seq": 2})
    assert [e["seq"] for e in store.replay()] == [1, 2]


@pytest.mark.parametrize("field,value", [
    ("event_id", "bad"), ("session_id", "bad"), ("seq", True), ("seq", 0),
    ("seq", 1.0), ("seq", 2**63), ("seq", None), ("schema_version", True),
    ("schema_version", 2), ("actor", "unknown"), ("actor", []),
    ("event_type", "unknown"), ("condition", "unknown"), ("task_id", None),
    ("timestamp_utc", "2026-01-01"), ("timestamp_utc", "2026-01-01T00:00:00"),
    ("timestamp_utc", "2026-01-01T00:00:00+01:00"), ("timestamp_utc", "bad"),
    ("payload", []), ("evidence_ids", None), ("evidence_ids", ["bad"]),
    ("evidence_ids", [uid(2), uid(2)]), ("policy_version", 1), ("model_id", ""),
])
def test_invalid_envelopes_are_atomic(store, field, value):
    candidate = event()
    candidate[field] = value
    with pytest.raises(ValidationError):
        store.append(candidate)
    store.append(event())
    assert store.replay()[0]["seq"] == 1


@pytest.mark.parametrize("field", [key for key in event()])
def test_required_envelope_fields(store, field):
    candidate = event()
    del candidate[field]
    with pytest.raises(ValidationError):
        store.append(candidate)


@pytest.mark.parametrize("kind", PAYLOADS)
def test_required_payload_fields(store, kind):
    for field in PAYLOADS[kind]:
        if kind == "task_presented":
            continue  # No payload schema specified by the foundation.
        candidate = event(kind=kind)
        del candidate["payload"][field]
        with pytest.raises(ValidationError):
            store.append(candidate)


@pytest.mark.parametrize("kind,field,value", [
    ("prediction", "probability", -0.1), ("prediction", "probability", 1.1),
    ("prediction", "probability", True), ("prediction", "probability", None),
    ("attempt", "attempt_index", 0), ("attempt", "attempt_index", True),
    ("attempt", "elapsed_ms", -1), ("attempt", "elapsed_ms", "0"),
    ("assistance", "type", "unknown"), ("assistance", "prompt_level", 4),
    ("assistance", "prompt_level", True), ("assistance", "text", None),
    ("assistance", "model_backed", "yes"), ("correction", "status", "confirmed"),
    ("context_confirmed", "confirming_actor", "unknown"),
    ("context_confirmed", "correction_event_id", "bad"),
    ("context_revoked", "confirmed_event_id", "bad"),
    ("outcome", "correct", 0), ("outcome", "phase", "unknown"),
    ("outcome", "error_class", 0), ("outcome", "evidence", []),
    ("outcome", "elapsed_ms", False), ("session_started", "configuration", []),
    ("session_ended", "status", ""),
])
def test_payload_validation(store, kind, field, value):
    candidate = event(kind=kind)
    candidate["payload"][field] = value
    with pytest.raises(ValidationError):
        store.append(candidate)
    assert store.replay() == []


@pytest.mark.parametrize("value", [float("nan"), float("inf"), (1,), {1: "bad"}, {1}, "\ud800"])
def test_non_json_values(store, value):
    candidate = event()
    candidate["payload"]["extra"] = value
    with pytest.raises(ValidationError):
        store.append(candidate)


def test_unknown_envelope_fields_and_cycles(store):
    with pytest.raises(ValidationError):
        store.append({**event(), "unknown": 1})
    candidate = event()
    candidate["payload"]["cycle"] = candidate
    with pytest.raises(ValidationError):
        store.append(candidate)


def test_assistance_versions(store):
    candidate = event(kind="assistance")
    candidate["policy_version"] = None
    with pytest.raises(ValidationError):
        store.append(candidate)
    candidate["policy_version"] = "synthetic-v1"
    candidate["payload"]["model_backed"] = True
    with pytest.raises(ValidationError):
        store.append(candidate)
    candidate["model_id"] = "synthetic-fake"
    store.append(candidate)


@pytest.mark.parametrize("field", ["participant_id", "seed", "task_set_version", "condition_assignment", "data_mode"])
def test_session_configuration_required_fields(store, field):
    candidate = event(kind="session_started")
    del candidate["payload"]["configuration"][field]
    with pytest.raises(ValidationError):
        store.append(candidate)


@pytest.mark.parametrize("probability", [0, 1])
def test_prediction_probability_boundaries(store, probability):
    candidate = event(kind="prediction")
    candidate["payload"]["probability"] = probability
    candidate["timestamp_utc"] = "2026-01-01T00:00:00.123456+00:00"
    store.append(candidate)


@pytest.mark.parametrize("correct", [True, False, None])
def test_outcome_observation_and_zero_are_preserved(store, correct):
    candidate = event(kind="outcome")
    candidate["payload"]["correct"] = correct
    candidate["payload"]["elapsed_ms"] = 0
    store.append(candidate)
    assert store.replay()[0]["payload"] == candidate["payload"]


def test_nullable_session_fields(store):
    candidate = event(kind="session_ended")
    candidate["task_id"] = None
    store.append(candidate)
    assert store.replay()[0]["task_id"] is None


def test_evidence_prior_same_session_only(store):
    candidate = event(2)
    for refs in ([uid(1)], [uid(2)]):
        candidate["evidence_ids"] = refs
        with pytest.raises(ValidationError):
            store.append(candidate)
    store.append(event(1, session=2000))
    candidate["evidence_ids"] = [uid(1)]
    with pytest.raises(ValidationError, match="cross-session"):
        store.append(candidate)
    store.append(event(3))
    candidate["evidence_ids"] = [uid(3)]
    store.append(candidate)
    assert store.replay(uid(1000))[-1]["seq"] == 2


def test_context_links_preserve_proposals_and_history(store):
    store.append(event(1, "correction"))
    candidate = event(2, "context_confirmed")
    candidate["payload"]["scope"] = "other"
    with pytest.raises(ValidationError, match="scope"):
        store.append(candidate)
    store.append(event(2, "context_confirmed"))
    store.append(event(3, "context_revoked"))
    assert [e["event_type"] for e in store.replay()] == ["correction", "context_confirmed", "context_revoked"]
    assert store.replay()[0]["payload"]["status"] == "proposed"


@pytest.mark.parametrize("kind", ["context_confirmed", "context_revoked"])
def test_context_rejects_missing_wrong_type_and_cross_session(store, kind):
    ref = 1 if kind == "context_confirmed" else 2
    with pytest.raises(ValidationError):
        store.append(event(3, kind))
    store.append(event(ref))
    with pytest.raises(ValidationError, match="wrong event type"):
        store.append(event(3, kind))
    with pytest.raises(ValidationError, match="cross-session"):
        store.append(event(3, kind, session=2000))


def test_prediction_before_outcome(store):
    store.append(event(1, "prediction"))
    store.append(event(2, "outcome"))
    with pytest.raises(ValidationError, match="before outcome"):
        store.append(event(3, "prediction"))
    candidate = event(3, "prediction")
    candidate["task_id"] = "other-synthetic-task"
    store.append(candidate)


def test_ordered_export_nulls_unicode_and_detachment(store):
    store.append(event(3, session=2000))
    candidate = event(1, "outcome")
    candidate["payload"]["note"] = "Synthetic café\n' ; DROP TABLE events; --"
    store.append(candidate)
    candidate["payload"]["note"] = "mutated"
    store.append(event(2))
    replay = store.replay()
    assert [e["event_id"] for e in replay] == [uid(1), uid(2), uid(3)]
    replay[0]["payload"]["correct"] = True
    first, second = io.StringIO(), io.StringIO()
    assert store.export_jsonl(first) == 3
    store.export_jsonl(second)
    assert first.getvalue() == second.getvalue()
    exported = [json.loads(line) for line in first.getvalue().splitlines()]
    assert exported == store.replay()
    assert exported[0]["payload"]["correct"] is None
    assert exported[0]["payload"]["elapsed_ms"] is None
    assert "café" in first.getvalue()
    selected = io.StringIO()
    assert store.export_jsonl(selected, uid(2000)) == 1
    assert store.export_jsonl(io.StringIO(), uid(9999)) == 0


def test_sql_constraints_and_append_only_triggers(tmp_path):
    path = tmp_path / "events.sqlite"
    with EventStore(path) as store:
        store.append(event())
    with sqlite3.connect(path) as db:
        for sql in ("UPDATE events SET seq=2", "DELETE FROM events"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)
        for values in ((uid(1), uid(2000), 1, "{}"), (uid(2), uid(1000), 1, "{}"),
                       (uid(2), uid(1000), 0, "{}")):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("INSERT INTO events VALUES (?, ?, ?, ?)", values)


def test_concurrent_writers_allocate_unique_sequences(tmp_path):
    path = tmp_path / "events.sqlite"

    def write(worker):
        with EventStore(path) as store:
            for index in range(10):
                store.append(event(worker * 10 + index + 1))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write, range(4)))
    with EventStore(path) as store:
        events = store.replay()
        assert [e["seq"] for e in events] == list(range(1, 41))
        assert len({e["event_id"] for e in events}) == 40


def test_lock_timeout_and_retry_consume_no_sequence(tmp_path):
    path = tmp_path / "events.sqlite"
    with EventStore(path, timeout=0.01) as store, sqlite3.connect(path) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            store.append(event())
        blocker.rollback()
        store.append(event())
        assert store.replay()[0]["seq"] == 1


def test_insert_failure_rolls_back_sequence(tmp_path):
    path = tmp_path / "events.sqlite"
    with EventStore(path) as store, sqlite3.connect(path) as db:
        db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        with pytest.raises(ValidationError, match="synthetic failure"):
            store.append(event())
        db.execute("DROP TRIGGER fail_insert")
        store.append(event())
        assert store.replay()[0]["seq"] == 1


def test_export_stream_failure_propagates(store):
    store.append(event())
    closed = io.StringIO()
    closed.close()
    with pytest.raises(ValueError):
        store.export_jsonl(closed)
    assert len(store.replay()) == 1

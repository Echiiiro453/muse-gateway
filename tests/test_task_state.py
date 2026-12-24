"""Unit tests for the executor task-state contract (muse/task_state.py)."""
import json
import time

import pytest

from muse.task_state import (
    TaskLedger,
    TaskStop,
    parse_report,
)


def report(**extra):
    base = {"id": "task-1", "step": "edit-1"}
    base.update(extra)
    return parse_report(base)


def ledger(tmp_path):
    return TaskLedger(tmp_path / "tasks.json")


# ---------------- parse_report ----------------

def test_parse_none_and_minimal():
    assert parse_report(None) is None
    r = parse_report({"id": "t", "step": "s"})
    assert (r.id, r.step, r.pending_step, r.max_model_requests,
            r.deadline_seconds, r.verification) == ("t", "s", "", 64, 2700, None)


def test_parse_unknown_field_rejected():
    with pytest.raises(ValueError, match="unknown field"):
        parse_report({"id": "t", "step": "s", "surprise": 1})


def test_parse_bool_not_int():
    with pytest.raises(ValueError, match="max_model_requests"):
        parse_report({"id": "t", "step": "s", "max_model_requests": True})
    with pytest.raises(ValueError, match="writing_uncertain"):
        parse_report({"id": "t", "step": "s", "writing_uncertain": 1})


def test_parse_bounds():
    with pytest.raises(ValueError, match="id"):
        parse_report({"id": "", "step": "s"})
    with pytest.raises(ValueError, match="deadline_seconds"):
        parse_report({"id": "t", "step": "s", "deadline_seconds": 0})
    with pytest.raises(ValueError, match="deadline_seconds"):
        parse_report({"id": "t", "step": "s", "deadline_seconds": 10801})
    with pytest.raises(ValueError, match="verification"):
        parse_report({"id": "t", "step": "s", "verification": "maybe"})
    with pytest.raises(ValueError):
        parse_report("nope")


# ---------------- begin: holds ----------------

def test_writing_uncertain_blocks_first_request(tmp_path):
    lg = ledger(tmp_path)
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(writing_uncertain=True), [])
    assert exc.value.reason == "verification_required"
    assert exc.value.side_effect_unknown is True
    assert exc.value.action == "verify_state"


def test_blocked_blocks_first_request(tmp_path):
    lg = ledger(tmp_path)
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(blocked=True, blocked_reason="no perms"), [])
    assert exc.value.reason == "blocked"
    assert exc.value.action == "blocked"
    assert exc.value.side_effect_unknown is False
    # explicit current-state declaration unblocks
    run = lg.begin("scope", report(), [])
    assert run.report.id == "task-1"


def test_uncertain_hold_survives_false_flag_until_receipt(tmp_path):
    lg = ledger(tmp_path)
    with pytest.raises(TaskStop):
        lg.begin("scope", report(writing_uncertain=True), [])
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(writing_uncertain=False), [])
    assert exc.value.reason == "verification_required"
    run = lg.begin("scope", report(writing_uncertain=False,
                                   verification="executed"), [])
    assert run.remaining_seconds() > 0


def test_pending_call_requires_tool_results_until_late_result(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.record_calls(["inv-1"])
    # next round without the tool result: hold
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(), [])
    assert exc.value.reason == "verification_required"
    assert exc.value.side_effect_unknown is True
    # late correlated result clears the hold
    run2 = lg.begin("scope", report(), ["inv-1"])
    assert run2.metadata("x")["pending_tool_calls"] == 0


def test_continuacao_write_ahead_exige_prova_apos_crash(tmp_path):
    path = tmp_path / "tasks.json"
    lg = TaskLedger(path)
    run = lg.begin("scope", report(pending_step="escrever"), [])
    run.record_calls(["inv-1"])
    lg.begin("scope", report(pending_step="escrever"), ["inv-1"])
    # O processo morre depois de autorizar o envio, antes de confirmar:
    # a nova instancia deve confiar no arquivo, nunca reenviar o efeito.
    restarted = TaskLedger(path)
    with pytest.raises(TaskStop) as exc:
        restarted.begin("scope", report(pending_step="escrever"), ["inv-1"])
    assert exc.value.action == "verify_state"
    assert exc.value.side_effect_unknown is True


def test_continuacao_confirmada_remove_marcador_write_ahead(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(pending_step="escrever"), [])
    run.record_calls(["inv-1"])
    continuation = lg.begin("scope", report(pending_step="escrever"), ["inv-1"])
    continuation.confirm_continuation()
    assert lg.begin("scope", report(pending_step="escrever"), []).report.id == \
        "task-1"


# ---------------- budget ----------------

def test_budget_persists_across_restart(tmp_path):
    path = tmp_path / "tasks.json"
    lg = TaskLedger(path)
    run = lg.begin("scope", report(max_model_requests=2), [])
    run.before_request()
    run.before_request()
    lg2 = TaskLedger(path)  # simulate process restart
    run2 = lg2.begin("scope", report(max_model_requests=2), [])
    with pytest.raises(TaskStop) as exc:
        run2.before_request()
    assert exc.value.reason == "task_budget_exhausted"


def test_step_budget_three_requests(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    for _ in range(3):
        run.before_request()
    with pytest.raises(TaskStop) as exc:
        run.before_request()
    assert exc.value.reason == "recovery_budget_exhausted"


def test_step_advance_requires_verified_previous(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(step="s1"), [])
    run.before_request()
    # advance without verified receipt of s1
    with pytest.raises(TaskStop):
        lg.begin("scope", report(step="s2", last_verified_step=""), [])
    # advance with receipt; cumulative budget is not reset
    run2 = lg.begin("scope", report(step="s2", last_verified_step="s1",
                                    verification="executed"), [])
    run2.before_request()
    meta = run2.metadata("x")
    assert meta["model_requests"] == 2  # carried over, no reset
    # going back to a visited step is a cycle
    with pytest.raises(TaskStop):
        lg.begin("scope", report(step="s1", last_verified_step="s2",
                                 verification="executed"), [])


def test_step_already_verified_rejects_same_step_dispatch(tmp_path):
    lg = ledger(tmp_path)
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(step="s1", last_verified_step="s1",
                                 verification="executed",
                                 pending_step="do it again"), [])
    assert exc.value.reason == "step_already_verified"


def test_not_executed_receipt_repeats_same_step_without_reset(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.record_calls(["inv-1"])
    run.before_request()
    run2 = lg.begin("scope", report(verification="not_executed"), [])
    assert run2.metadata("x")["pending_tool_calls"] == 0
    run2.before_request()
    # step budget carries over (original + 1 retry), no reset
    assert run2.metadata("x")["recovery_attempts"] == 1


def test_limits_never_increase_on_existing_task(tmp_path):
    lg = ledger(tmp_path)
    lg.begin("scope", report(max_model_requests=5, deadline_seconds=100), [])
    run = lg.begin("scope", report(max_model_requests=64, deadline_seconds=900),
                   [])
    assert run.report.max_model_requests == 5
    assert run.report.deadline_seconds == 100


def test_deadline_uses_wall_clock_and_survives_restart(tmp_path, monkeypatch):
    path = tmp_path / "tasks.json"
    lg = TaskLedger(path)
    lg.begin("scope", report(deadline_seconds=50), [])
    real_time = time.time
    monkeypatch.setattr(time, "time", lambda: real_time() + 60)
    lg2 = TaskLedger(path)
    run = lg2.begin("scope", report(deadline_seconds=50), [])
    with pytest.raises(TaskStop) as exc:
        run.before_request()
    assert exc.value.reason == "task_deadline_exceeded"


# ---------------- storage ----------------

def test_task_conflict_one_active_task_per_scope(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.record_calls(["inv-1"])  # keeps it open
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(id="task-2", step="s"), [])
    assert exc.value.reason == "task_conflict"
    assert exc.value.metadata["active_task_id"] == "task-1"


def test_multiple_ids_allowed_after_close(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(step="s1"), [])
    assert run.complete()  # pending_step empty, nothing outstanding
    run2 = lg.begin("scope", report(id="task-2", step="s2"), [])
    assert run2.report.id == "task-2"


def test_complete_requires_pending_step_and_calls_resolved(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(pending_step="do it"), [])
    assert run.complete() is False  # pending step lacks proof
    run2 = lg.begin("scope", report(pending_step="do it"), ["inv-1"])
    assert run2.complete() is False
    assert TaskLedger(tmp_path / "tasks.json").has_active("scope")
    clean = lg.begin("scope", report(), [])
    assert clean.complete() is True


def test_corrupt_state_fails_closed_and_is_not_overwritten(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text("{broken", encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    with pytest.raises(TaskStop) as exc:
        TaskLedger(path)
    assert exc.value.reason == "state_unavailable"
    assert path.read_text(encoding="utf-8") == before


def test_save_failure_fails_closed_before_authorizing(tmp_path, monkeypatch):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(max_model_requests=5), [])
    real_replace = __import__("os").replace

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("muse.task_state.os.replace", boom)
    with pytest.raises(TaskStop) as exc:
        run.before_request()
    assert exc.value.reason == "state_unavailable"
    monkeypatch.setattr("muse.task_state.os.replace", real_replace)


def test_scopes_are_isolated(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope-a", report(), [])
    run.record_calls(["inv-1"])
    run_b = lg.begin("scope-b", report(), [])
    run_b.before_request()
    assert lg.has_active("scope-a") and lg.has_active("scope-b")
    lg_b = TaskLedger(tmp_path / "tasks.json")
    assert lg_b.has_active("scope-a")


def test_state_file_shape(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.before_request()
    data = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    assert data["version"] == 1
    rec = data["tasks"]["scope"]["task-1"]
    assert rec["model_requests"] == 1
    assert set(rec) >= {"report", "pending_calls", "step_requests",
                        "model_requests", "steps_visited", "deadline_at"}


def test_record_calls_keeps_parallel_ids(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.record_calls(["a", "b"])
    run.record_calls(["c"])
    assert run.metadata("x")["pending_tool_calls"] == 3


# ---------------- regressions (review 18/12) ----------------

def test_sticky_receipt_blocks_redispatch_without_receipt(tmp_path):
    lg = ledger(tmp_path)
    lg.begin("scope", report(step="s1"), [])
    lg.begin("scope", report(step="s1", last_verified_step="s1",
                             verification="executed"), [])
    # a later report without verification cannot erase the receipt
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(step="s1", pending_step="redo write"), [])
    assert exc.value.reason == "step_already_verified"


def test_advance_without_receipt_is_rejected(tmp_path):
    lg = ledger(tmp_path)
    lg.begin("scope", report(step="s1"), [])
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(step="s2", last_verified_step="s1"), [])
    assert exc.value.reason == "task_conflict"


def test_receipt_bound_to_wrong_step_does_not_advance(tmp_path):
    lg = ledger(tmp_path)
    lg.begin("scope", report(step="s1"), [])
    lg.begin("scope", report(step="s1", last_verified_step="other",
                             verification="executed"), [])
    # sticky receipt is bound to "other", not to s1: no advance
    with pytest.raises(TaskStop):
        lg.begin("scope", report(step="s2", last_verified_step="s1"), [])


def test_begin_on_closed_task_conflicts(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    run.complete()
    with pytest.raises(TaskStop) as exc:
        lg.begin("scope", report(), [])
    assert exc.value.reason == "task_conflict"
    # a new id in the same scope still works
    assert lg.begin("scope", report(id="task-2", step="s2"), [])


def test_record_calls_bounds(tmp_path):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(), [])
    with pytest.raises(TaskStop) as exc:
        run.record_calls(["x" * 200])
    assert exc.value.reason == "task_conflict"
    for i in range(64):
        run.record_calls([f"inv-{i}"])
    with pytest.raises(TaskStop) as exc:
        run.record_calls(["inv-64"])
    assert exc.value.reason == "pending_limit_exceeded"


def test_save_failure_rolls_back_counters(tmp_path, monkeypatch):
    lg = ledger(tmp_path)
    run = lg.begin("scope", report(max_model_requests=5), [])
    run.before_request()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("muse.task_state.os.replace", boom)
    with pytest.raises(TaskStop):
        run.before_request()
    monkeypatch.setattr("muse.task_state.os.replace", lambda s, d: None)
    # phantom request rolled back, not ahead of disk
    assert run.metadata("x")["model_requests"] == 1

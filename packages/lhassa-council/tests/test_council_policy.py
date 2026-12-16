"""What Lhassa may do to Council without asking."""

from __future__ import annotations

import pytest

from lhassa.council import policy


@pytest.mark.parametrize("tool", ["today_overview", "list_tasks", "list_events", "search_notes", "get_note"])
def test_reads(tool):
    assert policy.classify(tool) == "read"


@pytest.mark.parametrize("tool", ["create_task", "create_note", "update_task_status"])
def test_low_risk_writes(tool):
    assert policy.classify(tool) == "write"


@pytest.mark.parametrize("tool", [
    "delete_task", "delete_note", "remove_event", "purge_notes", "create_transaction", "update_budget",
    "finance_summary_write", "transfer_funds", "make_payment", "delete_account", "revoke_token",
])
def test_money_and_removal_are_always_guarded(tool):
    assert policy.classify(tool) == "guarded"


@pytest.mark.parametrize("tool", ["", "  ", "brand_new_tool", "create_event", "update_note"])
def test_an_unknown_tool_is_guarded_never_a_silent_write(tool):
    assert policy.classify(tool) == "guarded"


def test_a_destructive_word_beats_the_table():
    assert policy.classify("delete_task") == "guarded"
    # even if a tool named like a known one were to carry a destructive word
    assert policy.classify("create_task_and_delete_others") == "guarded"


def test_scope_tables_cover_every_known_tool():
    assert set(policy.TOOL_SCOPES) == policy.READ_TOOLS - {"list_circles"} | policy.WRITE_TOOLS


def test_missing_scopes():
    assert policy.missing_scopes(["tasks:read", "events:read"]) == ["tasks:write", "notes:write"]
    assert policy.missing_scopes(list(policy.REQUIRED_SCOPES)) == []
    assert policy.missing_scopes([]) == list(policy.REQUIRED_SCOPES)

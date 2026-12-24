"""render_previous_findings: earlier findings must reach the /review prompt.

Ported from upstream qodo-ai/pr-agent. Without this block the model never sees
prior findings, so any dedupe instruction in the prompt is unenforceable.
"""

import json

from pr_agent.algo.review_finding_state import (
    newest_pr_piet_findings_state,
    parse_pr_piet_findings_state,
    render_previous_findings,
)


def _state():
    return {"findings": [
        {"finding_id": "a1", "state": "ACTIVE", "path": "pkg/mod.py",
         "line_start": 10, "line_end": 12,
         "body": "**[verified-bug] Null deref**\n\nCalling .get() on None raises.",
         "last_seen": "2026-11-01T10:00:00Z"},
        {"finding_id": "b2", "state": "RESOLVED", "path": "pkg/other.py",
         "line_start": 3, "line_end": 3,
         "body": "**[backlog] Rename helper**\n\nName is misleading.",
         "resolved_at": "2026-11-01T11:00:00Z"},
    ]}


def test_splits_header_and_content_back_out():
    entries = json.loads(render_previous_findings(_state(), 8000))
    assert entries[0]["issue_header"] == "[verified-bug] Null deref"
    assert entries[0]["issue_content"] == "Calling .get() on None raises."


def test_active_findings_come_before_resolved():
    entries = json.loads(render_previous_findings(_state(), 8000))
    assert [entry["state"] for entry in entries] == ["active", "resolved"]


def test_disabled_and_empty_cases_return_empty_string():
    assert render_previous_findings(_state(), 0) == ""
    assert render_previous_findings(None, 8000) == ""
    assert render_previous_findings({"findings": []}, 8000) == ""


def test_budget_drops_entries_that_do_not_fit():
    assert render_previous_findings(_state(), 120) == ""
    assert len(json.loads(render_previous_findings(_state(), 8000))) == 2


def _marker(entries):
    import json as _json
    payload = _json.dumps({"findings": entries}, separators=(",", ":"))
    return f"<!-- pr-piet-findings:v1 {payload} -->"


def test_parses_pr_piet_review_body_marker():
    body = "## review\n\nfindings text\n\n" + _marker([{
        "id": "pkg/a.py::[verified-bug] X", "state": "active", "path": "pkg/a.py",
        "start_line": 5, "end_line": 7, "header": "[verified-bug] X", "content": "boom",
    }])
    state = parse_pr_piet_findings_state(body)
    assert state is not None
    entry = state["findings"][0]
    assert entry["state"] == "ACTIVE"
    assert entry["finding_id"] == "pkg/a.py::[verified-bug] X"
    # The renderer splits the skeleton body back into header and content.
    rendered = json.loads(render_previous_findings(state, 8000))
    assert rendered[0]["issue_header"] == "[verified-bug] X"
    assert rendered[0]["issue_content"] == "boom"


def test_newest_state_wins_when_several_reviews_carry_one():
    older = _marker([{"id": "a", "state": "active", "path": "a.py", "header": "old", "content": "c"}])
    newer = _marker([{"id": "b", "state": "active", "path": "b.py", "header": "new", "content": "c"}])
    state = newest_pr_piet_findings_state(["no marker", older, "also none", newer])
    assert [finding["finding_id"] for finding in state["findings"]] == ["b"]


def test_missing_or_malformed_marker_yields_none():
    assert newest_pr_piet_findings_state(["plain", ""]) is None
    assert parse_pr_piet_findings_state("<!-- pr-piet-findings:v1 {not json} -->") is None
    assert parse_pr_piet_findings_state(_marker([])) is None

def test_dismissed_thread_overrides_pr_piet_marker_finding_by_body():
    from pr_agent.algo.findings import Finding

    state = parse_pr_piet_findings_state(_marker([{
        "id": "pkg/other.py::[backlog] Rename helper", "state": "active",
        "path": "pkg/other.py", "start_line": 3, "end_line": 3,
        "header": "[backlog] Rename helper", "content": "Name is misleading.",
    }]))
    dismissed = Finding(path="pkg/other.py",
                        body="**[backlog] Rename helper**\n\nName is misleading.",
                        line_start=3, line_end=3, reply="Won't fix: public API.")
    entries = json.loads(render_previous_findings(state, 8000, [dismissed]))
    assert [entry["state"] for entry in entries] == ["dismissed"]
    assert entries[0]["reply"] == "Won't fix: public API."
    assert entries[0]["issue_header"] == "[backlog] Rename helper"

# Captured from m0nklabs/pr-agent #2 (review 6500196117, 2026-12-24): a real
# PR-Piet inline comment (with the upstream location marker and the trailing
# `<!-- pr-piet-tier:1 -->` provenance marker) and the finding-state marker the
# same review embedded. The tier marker is not part of the finding text; if it
# leaks into the dismissed body, the fingerprint never matches the stored
# finding and the active entry survives next to the dismissed one.
_PR_PIET_COMMENT = (
    "**[hypothetical] Fallback path untested end-to-end**\n\nUNCERTAIN: The new tests mock `_load"
    "_dismissed_key_issues()` and fabricate the `Finding` body as `**{header}**` + content, so "
    "the production path this PR fixes is never exercised. Two things stay unverified: (1) the "
    "loader body is outside the diff, so if it guards on `_review_finding_state_enabled()`/`pub"
    "lish_output` it returns `[]` here and the fallback change is a no-op while the tests still"
    " pass; (2) the override depends on `normalize_finding` producing the same fingerprint from"
    " a real PR-Piet inline comment as from the marker's `header`/`content`. If the real commen"
    "t body differs (extra location marker, suggestion block, different emphasis), the stored A"
    "CTIVE finding survives next to the dismissed entry — the duplication this PR targets — wit"
    "h green tests. Confirm against the `_load_dismissed_key_issues` body and PR-Piet's `submit"
    "_review.py` comment template or a captured comment fixture.\n\n<!-- pr-agent-key-issue-locat"
    "ion: e064014e54fe -->\n\n<!-- pr-piet-tier:1 -->\n"
)

_PR_PIET_REVIEW_MARKER = (
    "<!-- pr-piet-findings:v1 {\"findings\":[{\"id\":\"tests/unittest/test_pr_reviewer_finding_state"
    ".py::[hypothetical] Fallback path untested end-to-end\",\"state\":\"active\",\"path\":\"tests/unit"
    "test/test_pr_reviewer_finding_state.py\",\"start_line\":1774,\"end_line\":1777,\"header\":\"[hypot"
    "hetical] Fallback path untested end-to-end\",\"content\":\"UNCERTAIN: The new tests mock `_loa"
    "d_dismissed_key_issues()` and fabricate the `Finding` body as `**{header}**` + content, so"
    " the production path this PR fixes is never exercised. Two things stay unverified: (1) the"
    " loader body is outside the diff, so if it guards on `_review_finding_state_enabled()`/`pu"
    "blish_output` it returns `[]` here and the fallback change is a no-op while the tests stil"
    "l pass; (2) the override depends on `normalize_finding` producing the same fingerprint fro"
    "m a real PR-Piet inline comment as from the marker's `header`/`content`. If the real comme"
    "nt body differs (extra location marker, suggestion block, different emphasis), the stored "
    "ACTIVE finding survives next to the dismissed entry — the duplication this PR targets — wi"
    "th green tests. Confirm against the `_load_dismissed_key_issues` body and PR-Piet's `submi"
    "t_review.py` comment template or a captured comment fixture.\"},{\"id\":\"PR-PIET-PATCH.md::[b"
    "acklog] Misnested patch entry\",\"state\":\"active\",\"path\":\"PR-PIET-PATCH.md\",\"start_line\":45,"
    "\"end_line\":59,\"header\":\"[backlog] Misnested patch entry\",\"content\":\"The new item 5 is inse"
    "rted between item 4 (`pr_agent/git_providers/github_provider.py`) and item 4's sub-bullets"
    " (`get_previous_review` falls back to formal review bodies...), so those bullets now read "
    "as part of item 5 and item 4 has no description. Move the item-5 block below the existing "
    "item-4 bullets so the delta list keeps its structure.\"}]} -->"
)


def test_real_pr_piet_inline_comment_overrides_its_stored_finding():
    from pr_agent.algo.findings import Finding
    from pr_agent.algo.inline_comment_dedup import strip_markers
    from pr_agent.commands.pr_reviewer import _without_fix_block

    state = parse_pr_piet_findings_state(_PR_PIET_REVIEW_MARKER)
    body = _without_fix_block(strip_markers(_PR_PIET_COMMENT).strip())
    assert "pr-piet-tier" not in body and "pr-agent-key-issue-location" not in body
    dismissed = Finding(
        path="tests/unittest/test_pr_reviewer_finding_state.py",
        body=body, line_start=1774, line_end=1777,
        reply="Added a captured-comment test and stripped the tier marker.",
    )
    entries = json.loads(render_previous_findings(state, 20000, [dismissed]))
    same_path = [entry for entry in entries
                 if entry["relevant_file"] == "tests/unittest/test_pr_reviewer_finding_state.py"]
    assert [entry["state"] for entry in same_path] == ["dismissed"]
    assert same_path[0]["reply"] == "Added a captured-comment test and stripped the tier marker."
    assert same_path[0]["issue_header"] == "[hypothetical] Fallback path untested end-to-end"

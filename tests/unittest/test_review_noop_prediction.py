"""A PR with nothing analyzable must finish the review as a no-op, not as a failed run.

Regression for the 2026-12-09 upstream sync: the fork's no-op branch replaced
upstream's skip branch and lost ``_review_done = True``, so ``run_clean`` and the
fallback retry treated a filtered-files-only review as incomplete.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from pr_agent.commands.pr_reviewer import PRReviewer


def _make_reviewer():
    reviewer = PRReviewer.__new__(PRReviewer)
    reviewer.git_provider = SimpleNamespace(
        pr=SimpleNamespace(title="t", number=1),
        get_pr_url=MagicMock(return_value="https://example.test/pull/1"),
    )
    reviewer.ai_handler = MagicMock()
    reviewer.token_handler = MagicMock()
    reviewer.token_handler.prompt_tokens = 0
    reviewer.token_handler.count_tokens.side_effect = len
    reviewer.pr_url = "https://example.test/pull/1"
    reviewer.vars = {"title": "t", "diff": "", "related_tickets": []}
    reviewer._get_prediction = AsyncMock()
    return reviewer


@pytest.mark.asyncio
async def test_filtered_files_only_review_marks_the_run_done_with_the_noop_prediction():
    reviewer = _make_reviewer()
    assert reviewer._review_done is False

    with (
        patch("pr_agent.commands.pr_reviewer.get_pr_diff", return_value=""),
        patch(
            "pr_agent.commands.pr_reviewer.fit_related_tickets_to_prompt_budget",
            side_effect=lambda _pr, variables, _system, _user, _model, **_kwargs:
            (variables, reviewer.token_handler),
        ),
        patch("pr_agent.commands.pr_reviewer.prepare_model_token_limits", new=AsyncMock()),
        patch("pr_agent.algo.token_budget.get_max_tokens", return_value=10000),
    ):
        await reviewer._prepare_prediction("deepseek-v4.1-flash-1214")

    assert reviewer._review_done is True
    assert reviewer.prediction == PRReviewer._no_reviewable_files_prediction()
    reviewer._get_prediction.assert_not_awaited()

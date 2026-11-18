"""Fallback 1.6: re-indent dedented block-scalar content.

Production incidents this repairs:
- guardian-llmprovider-gateway #106 (2026-11-13):
  "expected <block end>, but found '<block mapping start>'" — a dedented
  `if not catalog.usable:` statement inside `suggested_fix: |`.
- hungryfoodtool #18 (2026-11-18):
  "found character '`' that cannot start any token" — a template-literal
  backtick fence inside `suggested_fix: |`.
"""

from pr_agent.algo.utils import load_yaml


class TestRepairDedentedBlockScalars:
    def test_dedented_if_statement_inside_suggested_fix(self):
        # Guardian #106: the code inside suggested_fix dedents to column 0.
        text = (
            "review:\n"
            "  estimated_effort_to_review_[1-5]: 3\n"
            "  relevant_tests: |\n"
            "    No\n"
            "  key_issues_to_review:\n"
            "    - relevant_file: |\n"
            "        server/bridge.py\n"
            "      issue_header: |\n"
            "        [verified-bug] Missing guard\n"
            "      issue_content: |\n"
            "        The catalog is used before the guard.\n"
            "      start_line: 164\n"
            "      end_line: 175\n"
            "      suggested_fix: |\n"
            "            raise HTTPException(400, {'error': 'bad'})\n"
            "        if not catalog.usable:\n"
            "            raise HTTPException(503, 'stale')\n"
            "        model = catalog.models.get(body['model'])\n"
            "  security_concerns: |\n"
            "    No\n"
        )
        data = load_yaml(text)
        review = data.get("review") or data
        issues = review.get("key_issues_to_review")
        assert issues and isinstance(issues, list)
        fix = issues[0].get("suggested_fix") or ""
        assert "raise HTTPException(400" in fix
        assert "if not catalog.usable:" in fix
        assert "security_concerns" in review

    def test_backtick_fence_inside_suggested_fix(self):
        # hungryfoodtool #18: a template literal's closing backtick dedents.
        text = (
            "review:\n"
            "  key_issues_to_review:\n"
            "    - relevant_file: |\n"
            "        server/db.ts\n"
            "      issue_header: |\n"
            "        [verified-bug] Unsafe SQL\n"
            "      issue_content: |\n"
            "        The query interpolates user input.\n"
            "      start_line: 1\n"
            "      end_line: 5\n"
            "      suggested_fix: |\n"
            "          const q = database.prepare(`\n"
            "            SELECT * FROM store_products\n"
            "          `);\n"
            "  security_concerns: |\n"
            "    No\n"
        )
        data = load_yaml(text)
        review = data.get("review") or data
        issues = review.get("key_issues_to_review")
        assert issues and isinstance(issues, list)
        fix = issues[0].get("suggested_fix") or ""
        assert "`);" in fix
        assert "SELECT * FROM store_products" in fix

    def test_wellformed_input_is_untouched(self):
        # A document that already parses must survive byte-for-byte.
        text = (
            "review:\n"
            "  key_issues_to_review:\n"
            "    - relevant_file: |\n"
            "        a.py\n"
            "      issue_header: |\n"
            "        [backlog] Style\n"
            "      suggested_fix: |\n"
            "        x = 1\n"
            "  security_concerns: |\n"
            "    No\n"
        )
        data = load_yaml(text)
        review = data.get("review") or data
        assert (review.get("key_issues_to_review") or [{}])[0].get("suggested_fix") == "x = 1\n"

    def test_next_schema_key_terminates_scalar_normally(self):
        # A following schema key must NOT be pushed back into the scalar.
        text = (
            "review:\n"
            "  key_issues_to_review:\n"
            "    - relevant_file: |\n"
            "        a.py\n"
            "      suggested_fix: |\n"
            "          x = 1\n"
            "      issue_header: |\n"
            "        [backlog] Next key\n"
            "  security_concerns: |\n"
            "    No\n"
        )
        data = load_yaml(text)
        review = data.get("review") or data
        issues = review.get("key_issues_to_review")
        assert issues and issues[0].get("issue_header").strip() == "[backlog] Next key"

    def test_unparseable_garbage_still_fails(self):
        # The repair must not rescue nonsense; load_yaml returns {} for it.
        assert load_yaml("review:\n  key_issues_to_review: ][\n  broken: |") == {}

    def test_other_tools_benefits(self):
        # The repair is generic: dedented content under description: | too.
        text = (
            "description: |\n"
            "  Summary of the PR.\n"
            "        return body, model\n"
            "title: |\n"
            "  Fine\n"
        )
        data = load_yaml(text)
        assert "return body, model" in (data.get("description") or "")
        assert data.get("title", "").strip() == "Fine"

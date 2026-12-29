# PR-Piet fork patches

This fork diverges from upstream [The-PR-Agent/pr-agent](https://github.com/The-PR-Agent/pr-agent)
on purpose, and as little as possible. Goal: **one model call** (`/review`)
returns, per key issue, the exact replacement code, so the PR-Piet stack
(`m0nklabs/pr-piet`) can build ` ```suggestion ``` ` fences with GitHub's
"Apply" button — without the separate `/improve` call.

After the 2026-12-09 sync (upstream `c5af43a1`) the fix field is no longer a
fork-specific `suggested_fix`: upstream's `existing_code`/`improved_code` pair
carries it, and the prompt asks for a best-effort replacement under the same
`require_suggested_fix` gate. `m0nklabs/pr-piet` reads both names
(`submit_review.py`, PR #23), so Apply buttons survive either side.

## Deltas from upstream

1. `pr_agent/settings/pr_reviewer_prompts.toml`
   - Under `{%- if require_suggested_fix %}` the `improved_code` field is
     described as a mandatory best-effort replacement (never "empty string
     because I am unsure"), with an explicit example for an uncertain finding.
     Uncertainty is expressed in `issue_content` (`UNCERTAIN: ...` /
     `not verified`), Copilot-style. Origin: guardian-llmprovider-gateway PR #8
     produced a finding with an empty fix, i.e. no Apply button.
   - **Known limitation** (measured with deepseek-v4-flash-0731): the model does
     not consistently emit the `UNCERTAIN:` marker; the best-effort fix half
     works, the uncertainty marker is unreliable model behaviour, not a prompt
     bug.
   - The `issue_header` schema field requires one of `[verified-bug]` /
     `[hypothetical]` / `[backlog]`, because the verdict grader keys on it.
   - The template is rendered with StrictUndefined, so every renderer must
     supply `require_suggested_fix`: `PRReviewer` sets it in `self.vars`
     (string-safe coercion) and `tests/unittest/test_repo_context.py` includes
     it in the prompt variables used for the render test.
2. `pr_agent/agent/command_registry.py`
   - `"review2": CommandSpec(PRReviewer, check_run="review", takes_comment_id=True,
     plain_diff_markdown=True, json_output="review")` — the manual second-opinion
     alias, a full alias of `review`. The caller (PR-Piet's reusable workflow,
     tier-2 job) sets `config.model` to the tier-2 model, so the alias only has
     to select the review command. Without the entry pr-agent logs
     `Unknown command: review2`; a host-side rewrite of the event payload does
     not work because actions/runner re-materialises `event.json` before every
     action step (`ExecutionContext.WriteWebhookPayload`, `ActionRunner.cs`).
   - Because the CLI command sets are derived from the registry, upstream tests
     that pin that matrix (`tests/unittest/test_cli_plain_diff_mode.py`,
     `tests/unittest/test_command_registry.py`) list `review2` alongside the
     other review aliases.
3. `pr_agent/agent/pr_agent.py` — **`/review=<model>` parsing (2026-10-25)**
   - The tokenizer keeps the first token intact, so `/review=z-ai/glm-5.3`
     used to fail as `Unknown command`. The command dispatch strips the
     `=<value>` suffix when the prefix names a registered command, leaving a
     plain `/review`. The model itself is never taken from the raw comment
     text: the caller validates it against the open-weights allowlist and sets
     `config.model`; otherwise a comment could bypass the allowlist.
4. `pr_agent/algo/review_finding_state.py`
   - `parse_pr_piet_findings_state` / `newest_pr_piet_findings_state`: PR-Piet
     runs with `publish_output=false` and writes its finding state into its own
     review body (`<!-- pr-piet-findings:v1 ... -->`). Upstream only reads issue
     comments, so the fork parses review bodies too. Used by
     `_load_previous_findings_context` as a fallback after upstream's route.
5. `pr_agent/git_providers/github_provider.py`
   - `get_previous_review` falls back to formal **review** bodies as the
     incremental anchor when no issue comment carries a pr-agent marker
     (PR-Piet deletes the guide comment). Uses upstream's authorship check and
     `_ensure_utc`.
   - `get_previous_review()` scans formal GitHub reviews (`pr.get_reviews()`)
     alongside issue comments, wrapped in a light `_ReviewAnchor` because
     reviews carry `submitted_at` rather than `created_at`. Without this branch
     `/review -i` never found an anchor and every push ran a full review
     (logged as "No previous review found, will review the entire PR").
   - Interplay with PR-Piet: `submit_review.py` writes the identity marker
     (`<!-- pr-agent:review:full -->` or `...:incremental -->`) into our plain
     review body, derived from the fresh pr-agent comment.
6. `pr_agent/commands/pr_reviewer.py`
   - `self.vars` gets `'require_suggested_fix':
     get_settings().pr_reviewer.get('require_suggested_fix', False)`,
     string-safely coerced like `is_true()`, so an env value `"false"` is not
     read as enabled.
   - PR-Piet finding-state fallback: `_load_pr_piet_findings_state()` reads
     review bodies through `review_finding_state` and renders previous findings
     from them when upstream's persistent finding-state route yields nothing
     (PR-Piet runs with `publish_output=false`).
   - **No-op review for a PR with nothing analyzable.** When every changed file
     is filtered out (or only deletion notices remain), `_prepare_prediction`
     sets `self.prediction = self._no_reviewable_files_prediction()` and
     `self._review_done = True` instead of going silent. The prediction is a
     schema-valid review with `no_reviewable_files: true` and
     `security_concerns: No` (a bare `No` because `is_value_no()` keys the
     "Possible security concern" label off that field; a sentence or `No.`
     would label every lockfile-only PR as a security risk). The run stays
     clean and PR-Piet's `submit_review.py` can render an explicit "nothing to
     review" message. A genuine empty diff with source files still raises
     `FallbackEligibleError`, so the model fallback chain keeps working.
     Upstream's equivalent skip branch also sets `_review_done = True`; the
     fork's replacement branch has to set it too.
7. `pr_agent/algo/output_models.py`
   - `Review.no_reviewable_files: bool | None` — the schema field the no-op
     review above carries, so the action reports a no-op review instead of
     failing the run.
8. `pr_agent/algo/ai_handlers/litellm_ai_handler.py` + `pr_agent/settings/configuration.toml`
   - Opt-in reasoning budget for OpenAI-compatible gateway models:
     `config.reasoning_max_tokens > 0` → `extra_body.reasoning.max_tokens=N`
     plus the log line `Applying reasoning budget for {model}: reasoning.max_tokens={N}`.
     Gate: only models with prefix `openai/`.
     **Upstream has native reasoning-budget support since the litellm refactor
     (2026-09), but only via `openrouter.reasoning_max_tokens` in
     `_apply_openrouter_request_controls`, which activates only for
     `openrouter/` models** — our gateway models routed as
     `openai/z-ai/glm-5.3-flash` have no upstream-native equivalent, so this
     block stays. `reasoning_max_tokens` and `reasoning_effort` are mutually
     exclusive downstream (OpenAI-compatible gateways reject both), so when the
     budget is active it suppresses `reasoning_effort` for that `openai/`
     route only; upstream's `openrouter.reasoning_effort` still works for
     genuine `openrouter/` models. PR-Piet sets
     `config.reasoning_max_tokens=32000` through the workflow env.
   - `config.additional_streaming_models` (list of model names, or an
     env-style string) extends `STREAMING_REQUIRED_MODELS`, so an operator can
     opt a gateway model into streaming without a code change — e.g. reasoning
     models whose long generations outlive a provider's non-streaming wall
     (OpenRouter ~600 s, measured 2026-10-27).
   - Both keys are declared in `[config]` of `configuration.toml` with one-line
     comments under 160 characters.
     `config.reasoning_max_tokens` is host-only for comment/CLI arguments
     (`CLI_HOST_ONLY_KEYS_BY_SECTION["config"]`), matching the boundary on
     `config.reasoning_effort` and `openrouter.reasoning_max_tokens` because it
     raises model spend; a repository `.pr_agent.toml` may still set it.
     `config.additional_streaming_models` stays comment-overridable and is
     listed in the `COMMENT_OVERRIDABLE_KEYS` ledger in
     `tests/unittest/test_config_comment_overrides.py`.
   - `docs/docs/usage-guide/configuration_reference.md` is generated from
     `configuration.toml`; regenerate it when these keys change.
     `tests/unittest/test_config_reference.py` pins the active-key count
     (currently 307) and the 160-character description limit.
9. `pr_agent/servers/github_action_runner.py`
   - `_run_auto_command(command_class, pr_url, *, fatal=True)`: the review keeps
     `fatal=True` (a model failure must be a red run, never a silent
     degradation). `auto_describe` runs with `fatal=False`: the runner executes
     every enabled command inside one step, and an exception from the auxiliary
     describe command used to abort the step before the review ran (measured
     2026-11-08 on `m0nklabs/lastsync#6`, a `.gitignore`-only PR where the
     filtered empty diff made `/describe` raise). Auxiliary failures are now
     logged and the remaining commands continue.
10. `action.yaml` + `Dockerfile.github_action`
    - `image: 'Dockerfile.github_action'` (from-source build) instead of
      `Dockerfile.github_action_dockerhub` (**CRUCIAL**: the dockerhub variant
      is only `FROM pragent/pr-agent:github_action` — a prebuilt upstream image
      from Docker Hub. Without this change the fork source never enters the
      container and the prompt patch plus the `require_suggested_fix` setting
      have no effect; the settings see the env var, but the running pr-agent
      package does not know the field.)
    - **Sync 2026-09-23:** upstream deleted `Dockerfile.github_action` (commit
      `e8077630`, "fold github_action Dockerfile ... into existing
      definitions") and now builds the GHA image as target `github_action` in
      `docker/Dockerfile` (uv-based: `uv sync --frozen` from `pyproject.toml` +
      `uv.lock`, then `COPY pr_agent pr_agent`). GitHub docker-actions cannot
      pass `--target`, so this fork keeps a standalone
      `Dockerfile.github_action` that copies upstream's `base` stage and
      `github_action` stage 1:1. **Keep in sync: when upstream changes
      `docker/Dockerfile`, mirror the change here.** E2E lesson (pr-piet-test
      PR #15, run 35859322161): without this file the docker build fails with
      "Dockerfile.github_action: no such file or directory" — the merge drops
      the file silently (fork changed action.yaml, upstream deleted the
      Dockerfile: no conflict).
11. `.github/workflows/pr-piet.yml`
    - The fork's own caller workflow for PR-Piet on this repository (single-call
      review, tier-2 disabled, same concurrency grouping as the other callers).

12. `pr_agent/commands/pr_reviewer.py` + `pr_agent/algo/review_finding_state.py` + `pr_agent/algo/inline_comment_dedup.py` — **dismissed threads on the PR-Piet route (2026-12-24)**
    - PR-Piet runs with `config.publish_output=false`, so upstream's
      `_review_finding_state_enabled()` is false: `_load_previous_findings_context`
      took the PR-Piet fallback and never passed the human-resolved threads.
      A finding whose thread was answered and resolved stayed `active` in the
      review-body state and was repeated every round (measured on
      m0nklabs/pr-piet #31, 2026-12-24).
    - The fallback now passes `_load_dismissed_key_issues()` (no gate on
      publish_output; it walks `_iter_review_threads()` and requires resolved,
      authored_by_agent and the location marker) into
      `render_previous_findings(state, max_chars, dismissed)`, and a dismissed
      thread replaces a stored PR-Piet finding by its path+body fingerprint too
      (PR-Piet ids are `path::header`, not the fingerprint).
    - `_strip_markers` also removes PR-Piet's trailing
      `<!-- pr-piet-tier:N -->` provenance marker: without that the dismissed
      body differed from the stored `**header**\n\ncontent` body and the
      fingerprints never matched (measured on m0nklabs/pr-agent #2 review
      6500196117: 698c2e3bbc81 vs 3205564399a0).
    - pr-piet side: `submit_review.py` adds the upstream
      `<!-- pr-agent-key-issue-location: <12 hex> -->` marker to its inline
      comments, which `_load_dismissed_key_issues` requires. Threads created
      before that deploy carry no marker and are not read as dismissed.
    - Tests: `test_render_previous_findings.py` uses the captured real PR-Piet
      comment + review state marker; `test_pr_reviewer_finding_state.py` pins
      the fallback passing the dismissed list.

13. `pr_agent/commands/pr_description.py`
    - `_prepare_pr_answer` renders schema-invalid list values without crashing:
      `_join_list_value` stringifies non-string items instead of calling
      `.rstrip()` on them, and a non-string `description` is coerced with
      `str()`. Origin: m0nklabs/business-tycoon #24 (2026-12-28), where
      deepseek-v4.1-flash-1214 emitted a schema-invalid description, the schema
      validator logged a warning, and rendering raised
      `'dict' object has no attribute 'rstrip'`, recording a command failure
      that failed the whole action.

## Behavior

- **Default (`pr_reviewer.require_suggested_fix = false`, upstream default):
  identical to upstream.** The field is not asked of the model; no extra
  tokens, no output change.
- With `pr_reviewer.require_suggested_fix = true` (e.g. via GitHub Actions env
  `pr_reviewer.require_suggested_fix: "true"`) the reviewer prompt asks the
  model per key issue for the exact replacement code for
  `start_line..end_line`. The field flows unchanged into the action output
  (`github_action_config.enable_output=true`, key `review` →
  `key_issues_to_review[].existing_code` / `improved_code`, the upstream names;
  the PR-Piet wrapper reads both those and the older `suggested_fix`). The
  rendered markdown body does not change (rendering reads only the known
  fields).
- A PR with nothing analyzable produces a no-op review with
  `no_reviewable_files: true` and a clean `security_concerns: No` verdict
  rather than a failed run.

## Upstream sync procedure

1. Sync the fork with upstream.
2. Verify that ALL deltas from "Deltas from upstream" survive the merge —
   including the file `Dockerfile.github_action`: git sees "fork changes
   action.yaml / upstream deletes Dockerfile" as non-overlapping and does NOT
   conflict; the E2E docker build is the only reliable check.
3. Re-test: a Jinja render of `pr_reviewer_prompts.toml` with
   `require_suggested_fix` true/false must render without `StrictUndefined`
   errors; the config reference generator must reproduce
   `configuration_reference.md` (and the active-key count in
   `test_config_reference.py` must match); the targeted unit tests that pin
   the fork deltas (`test_cli_plain_diff_mode.py`, `test_command_registry.py`,
   `test_config_comment_overrides.py`, `test_config_reference.py`,
   `test_repo_context.py`, `test_review_large_diff_chunking.py`) must pass;
   and run E2E on `m0nklabs/pr-piet-test`.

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
2. `pr_agent/agent/command_registry.py`
   - `"review2": CommandSpec(PRReviewer, ...)` — the manual second-opinion
     alias. The caller (PR-Piet's reusable workflow, tier-2 job) sets
     `config.model` to the tier-2 model, so the alias only has to select the
     review command. Without the entry pr-agent logs `Unknown command: review2`;
     a host-side rewrite of the event payload does not work because
     actions/runner re-materialises `event.json` before every action step
     (`ExecutionContext.WriteWebhookPayload`, `ActionRunner.cs`).
3. `pr_agent/algo/review_finding_state.py`
   - `parse_pr_piet_findings_state` / `newest_pr_piet_findings_state`: PR-Piet
     runs with `publish_output=false` and writes its finding state into its own
     review body (`<!-- pr-piet-findings:v1 ... -->`). Upstream only reads issue
     comments, so the fork parses review bodies too. Used by
     `_load_previous_findings_context` as a fallback after upstream's route.
4. `pr_agent/git_providers/github_provider.py`
   - `get_previous_review` falls back to formal **review** bodies as the
     incremental anchor when no issue comment carries a pr-agent marker
     (PR-Piet deletes the guide comment). Uses upstream's authorship check and
     `_ensure_utc`.
5. `pr_agent/commands/pr_reviewer.py` + `pr_agent/algo/review_finding_state.py` — **dismissed threads on the PR-Piet fallback (2026-12-24)**
   - PR-Piet runs with `config.publish_output=false`, so upstream's
     `_review_finding_state_enabled()` is false and the PR-Piet fallback
     (`_load_pr_piet_findings_state()` -> `render_previous_findings(state, max_chars)`)
     never received human-resolved threads. A finding whose thread was answered
     and resolved stayed `active` and was repeated every round (measured on
     m0nklabs/pr-piet #31, 2026-12-24).
   - The fallback now passes `_load_dismissed_key_issues()` too, and
     `render_previous_findings` matches a dismissed thread against a stored
     PR-Piet finding by its path+body fingerprint (PR-Piet ids are
     `path::header`, not the fingerprint), so the dismissed entry replaces the
     active one.
   - pr-piet side: `submit_review.py` adds the upstream
     `<!-- pr-agent-key-issue-location: <12 hex> -->` marker to its inline
     comments, which `_load_dismissed_key_issues` requires; its trailing
     `<!-- pr-piet-tier:N -->` provenance marker is stripped by
     `_strip_markers` so the dismissed body equals the stored
     `**header**\n\ncontent` body (measured: 698c2e3bbc81 vs 3205564399a0
     before, equal after).
2. `pr_agent/commands/pr_reviewer.py` (was `pr_agent/tools/pr_reviewer.py` tot upstream 69c4becd)
   - `self.vars` krijgt `'require_suggested_fix':
     get_settings().pr_reviewer.get('require_suggested_fix', False)`
     (string-safe gecoerceerd, zoals `is_true()`).
3. `action.yaml` + `Dockerfile.github_action`
   - `image: 'Dockerfile.github_action'` (from-source build) i.p.v.
     `Dockerfile.github_action_dockerhub` (**CRUCIAAL**: de dockerhub-variant
     is alleen `FROM pragent/pr-agent:github_action` — een prebuilt upstream
     image van Docker Hub. Zonder deze wijziging komt de fork-broncode nóóit
     in de container en heeft patch 1+2 geen effect; de settings zien de env-
     var wél, maar het draaiende pr-agent-pakket kent het veld niet.)
   - **Sync 2026-09-23:** upstream heeft `Dockerfile.github_action` verwijderd
     (commit `e8077630`, "fold github_action Dockerfile ... into existing
     definitions") en bouwt het GHA-image nu als target `github_action` in
     `docker/Dockerfile` (uv-gebaseerd: `uv sync --frozen` uit
     `pyproject.toml` + `uv.lock`, daarna `COPY pr_agent pr_agent`).
     GitHub docker-actions kunnen geen `--target` meegeven, dus deze fork
     houdt een standalone `Dockerfile.github_action` bij die de upstream
     `base`-stage + `github_action`-stage 1:1 kopieert. **Keep-in-sync:
     bij upstream-wijzigingen aan `docker/Dockerfile` die kopij herhalen.**
     E2E-les (pr-piet-test PR #15, run 35859322161): zonder dit bestand faalt
     de docker build met "Dockerfile.github_action: no such file or
     directory" — de merge dropt het bestand geruisloos (fork wijzigde
     action.yaml, upstream verwijderde het Dockerfile: geen conflict).
4. `pr_agent/algo/ai_handlers/litellm_ai_handler.py` (commit `3934878`)
   - Opt-in reasoning-budget voor OpenAI-compatibele gateway-modellen:
     `config.reasoning_max_tokens > 0` → `extra_body.reasoning.max_tokens=N`
     + logregel `Applying reasoning budget for {model}: reasoning.max_tokens={N}`.
     Gate: alleen modellen met prefix `openai/`. **Upstream heeft (na de
     litellm-refactor, 2026-09) wél native reasoning-budget, maar uitsluitend
     via `openrouter.reasoning_max_tokens` in `_apply_openrouter_request_controls`,
     dat alleen activeert voor `openrouter/`-modellen** — voor onze
     `openai/`-gerouteerde gateway-modellen (`openai/z-ai/glm-5.3-flash`)
     bestaat geen upstream-native equivalent, dus dit blok blijft nodig.
     PR-Piet zet `config.reasoning_max_tokens=32000` (workflow-env).

5. `pr_agent/agent/pr_agent.py` — **`/review2`-alias (2026-10-03)**
   - `command2class["review2"] = PRReviewer`: pr-piet's tier-2 job draait
     dezelfde action met `config.model = model_tier2`, dus de alias hoeft
     alleen de review-tool te kiezen. Zonder de alias logt de container
     `Unknown command: review2` en wordt de job rood.
   - **Waarom geen workflow-side oplossing:** een host-step die
     `GITHUB_EVENT_PATH`'s `comment.body` naar `/review` herschrijft werkt
     niet — actions/runner (v2.337.0) hermaterialiseert het event-bestand
     vóór ÉLKE action-step uit het interne context-geheugen
     (`ExecutionContext.WriteWebhookPayload`, `ActionRunner.cs:141`). Bewezen
     in de E2E van pr-piet-test PR #19: host-log `comment.body → /review`,
     container-log `Unknown command: review2`.
   - Aanleiding: operator-besluit 2026-10-03 — tier 2 draait niet meer
     automatisch, maar moet op verzoek kunnen (`/review2`).

6. `pr_agent/git_providers/github_provider.py` — **incrementeel anker in
   formele reviews (2026-10-03)**
   - `get_previous_review()` scant naast issue-comments nu ook **formele
     GitHub-reviews** (`pr.get_reviews()`), gewikkeld in een lichte
     `_ReviewAnchor` (reviews hebben `submitted_at`, geen `created_at`).
   - Aanleiding: pr-piet verwijdert de pr-agent guide-comments bewust
     (één-post-beleid) en post de review als formele review; zónder deze
     tak vond `/review -i` nooit een anker en draaide élke push een
     volledige review (gelogd als "No previous review found, will review
     the entire PR").
   - Samenspel met pr-piet: `submit_review.py` schrijft de identity-marker
     (`<!-- pr-agent:review:full -->` of `...:incremental -->`) in onze
     sobere review-body, afgeleid van de verse pr-agent-comment.

## Gedrag

- **Default (`pr_reviewer.require_suggested_fix = false`, upstream-default):
  identiek aan upstream.** Het veld wordt niet aan het model gevraagd; geen
  extra tokens, geen output-wijziging.
- Met `pr_reviewer.require_suggested_fix = true` (bijv. via GitHub Actions env
  `pr_reviewer.require_suggested_fix: "true"`) vraagt de reviewer-prompt het
  model per key-issue om de exacte vervangingscode voor
  `start_line..end_line`. Het veld stroomt ongewijzigd door naar de
  action-output (`github_action_config.enable_output=true`, key `review` →
  `key_issues_to_review[].suggested_fix`). De gerenderde markdown-body verandert
  niet (rendering leest alleen de bekende velden).

## Upstream sync-procedure

1. Sync de fork met upstream.
2. Verifieer dat ALLE patches uit "Wijzigingen t.o.v. upstream" de merge
   overleven — inclusief het bestand `Dockerfile.github_action`: git ziet
   "fork wijzigt action.yaml / upstream verwijdert Dockerfile" als
   non-overlapping en conflicteert NIET; de E2E docker-build is de enige
   betrouwbare controle.
3. Her-test: Jinja-render van `pr_reviewer_prompts.toml` met
   `require_suggested_fix` true/false moet zonder `StrictUndefined`-errors
   renderen, en E2E op `m0nklabs/pr-piet-test`.

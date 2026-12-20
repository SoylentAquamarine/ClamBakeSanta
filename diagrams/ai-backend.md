# AI Backend — Multi-Provider Fallback Chain

How haiku generation actually calls an AI, why it's not just one provider, and
how to test/extend it without risking a live post to real subscribers/socials.

## Why this exists

GitHub Models (the original free AI backend) was fully retired 2026-07-30 with
no warning, which silently zeroed out haiku generation for 10 days before
anyone noticed (see `state/run_log/` history around 2026-07-31). The fix
wasn't "pick a new provider" — free AI provider tiers turned out to be
individually unreliable (deprecated models, shared-pool rate limits, quota
quirks). The real fix was: **never depend on just one provider again**, plus
an immediate email alert if a day still produces zero haikus despite that.

## The cascade

```mermaid
flowchart TD
    THEME(["One theme, e.g.\n'National Rice Pudding Day'"])
    THEME --> P1

    subgraph P1["Provider 1: primary (Groq)"]
        P1A["Attempt 1..5\ntemperature=0.85"] --> P1CHECK{Valid 5-7-5\nor still trying?}
        P1CHECK -- "valid" --> DONE
        P1CHECK -- "permanent error\n(bad key/model, 401/404/402...)" --> P1SKIP["Skip remaining\nattempts for this provider"]
        P1CHECK -- "transient error or\nsyllable mismatch,\nattempts left" --> P1A
    end

    P1SKIP --> P2
    P1CHECK -- "5 attempts exhausted,\nstill no valid haiku" --> P2

    subgraph P2["Provider 2: mistral"]
        P2A["Same 5-attempt loop"]
    end
    P2 --> P3["Provider 3: cohere\n(same loop)"]
    P3 --> PN["... down through\nconfig.yml ai.fallback,\nin order"]
    PN --> LAST["Last provider\n(huggingface)"]

    LAST -- "also exhausted" --> WB(["Raise WritersBlock\nfor this theme only"])
    DONE(["Return haiku_text, counts\nto process() for this theme"])

    style DONE fill:#2d6a4f,color:#fff
    style WB fill:#c1121f,color:#fff
    style P1SKIP fill:#e76f51,color:#fff
```

This whole cascade runs **once per theme**, independently. A theme that
succeeds on the primary provider never touches the fallback chain. A theme
that fails on the primary tries every fallback in order before it's marked
writer's block — see [Writer's Block Handling](writers-block.md) for what
happens after that (fallback theme, `state/writers_block/` logging, etc).

Code: `_generate()` in `plugins/engines/clambakesanta.py` runs the cascade;
`_providers()` in the same file builds the ordered list from config + env vars.

## Current provider chain

Ordered by confidence, in `config.yml` under `ai.fallback` (primary is set by
`ai.model` + `CBS_AI_KEY`/`CBS_AI_BASE_URL` env vars, not the fallback list).

| # | Provider | Status (as of 2026-12-20) | Model | Notes |
|---|---|---|---|---|
| 1 | **Groq** (primary) | ✅ Working | `openai/gpt-oss-20b` | Unchanged — isolation test (forced via `GROQ_API_KEY`) resolved 3/3 themes directly on primary. Same recurring pattern as every previous round: empty-content/`finish_reason=length` hiccups and syllable mismatches, all auto-retried fine within the 5-attempt budget, no genuine failures |
| 2 | **Mistral** | ❌ Still failing — error signature changed | `mistral-small-latest` | **Status change**: every attempt this round (whole-chain test, 4 cascade hits) now gets an immediate `402 "You need a subscription to access this API."` — previously (since 2026-09-27) this was a `429 "Rate limit exceeded"`. A 429 reads as recoverable quota exhaustion; a 402 reads as the free tier no longer being available to this key/account at all. Still not fixable via config. **Recommendation for the user**: check the Mistral console — this may mean the free tier was discontinued for this account, not just temporarily exhausted |
| 3 | **Cohere** | ❌ Newly fully failing | `command-r7b-12-2024` | **Status change from last round's "⚠️ degraded (1/3 succeeded)"**: got HTTP 200 on every call this round (no API errors), but failed syllable validation on **all 4 of 4** cascade hits this round (20/20 attempts) — mostly "got unknown" (unparseable), some wrong syllable counts, one explicit word-choice rejection. Zero successes this round vs. 1/3 last round. No repeat of the isolation-test-only `422 reasoning_effort` error. Not an API/config issue — looks like output-quality variance, not something fixable via config |
| 4 | **Cerebras** | ❌ Still blocked | `gpt-oss-120b` | Unchanged since 2026-08-17 — every call this round still returns `402 payment_required`, fast-skipped correctly as permanent. Still no payment method on file. Not fixable via config |
| 5 | **OpenRouter** | ⚠️ Still unreliable | `google/gemma-4-31b-it:free` | Unchanged — `429 "Provider returned error"` on every attempt across every pass-through this round, exhausted 5/5 every time. Congested shared `:free` pool, not fixable by retrying |
| 6 | **Pollinations** | 🔴 Newly failing | `openai` | **Status change from last round's "🟢 working"**: every attempt this round gets an immediate `400 "Invalid model or alias: \"openai/gpt-6-luna:classic\". Must be a valid model name or alias."` — note the error names a *different* model string than what we send (`openai`), implying Pollinations' `openai` alias now resolves server-side to a model id that provider has itself deprecated/renamed. **Root cause unconfirmed**: `text.pollinations.ai` is blocked by this session's network policy (DNS `ENOTFOUND` — a destination-not-allowed block), so Pollinations' current model list/docs could not be fetched directly as rule 3 calls for. Per that rule, not guessing a replacement model id blind. **Needs the user's manual action**: check Pollinations' current text-model list (e.g. `GET https://text.pollinations.ai/models`) for whatever alias now replaces `openai`, and update `config.yml`'s `fallback[].model` for this entry |
| 7 | **Gemini** | 🔴 Still failing — failure mode changed | `gemini-3.8-flash` | **Status change**: last round this was `429`/bare `503` rate-limiting with zero themes resolved. This round, Gemini returned HTTP 200 on nearly every call but the content failed syllable parsing ("got unknown") on **every single attempt observed (20/20)** — looks like the gpt-oss-style "spent the token budget on hidden reasoning" pattern (rule 1), not rate-limiting. **Tested the hypothesis**: forced Gemini into `primary` via isolation (which auto-applies `reasoning_effort: "low"` per rule 1's caveat) — the one clean attempt obtained before this session's own prior heavy Gemini testing triggered self-inflicted `429`s *still* came back "got unknown", so `reasoning_effort: low` does **not** appear to fix it (inconclusive but leaning negative — no config.yml change applied). `ai.google.dev`'s OpenAI-compat docs are blocked by this session's network policy (DNS `ENOTFOUND`), so this could not be verified against live docs per rule 3; third-party search results say Gemini 3-family models cannot fully disable thinking (unlike Gemini 2.5, `reasoning_effort: "none"` isn't honored). **Needs the user's manual action**: check Gemini's current docs for `thinking_config`/`thinking_budget` behavior on `gemini-3.8-flash` via `extra_body`, ideally from a network path that isn't blocked, and re-test without other Gemini calls competing for rate limit in the same session |
| 8 | **Fireworks** | 🔴 Still failing | `accounts/fireworks/models/gpt-oss-120b` | Unchanged from last round's "Newly failing" — every attempt this round (whole-chain test) still gets an immediate `404 "Model not found, inaccessible, and/or not deployed"`, correctly fast-skipped as permanent. `fireworks.ai` is still blocked by this session's network policy, so live docs still can't be checked from here. **Needs the user's manual action** (unchanged): check the Fireworks dashboard/current docs for `gpt-oss-120b`'s deployment status, and either redeploy it or swap in whichever model is *currently* on their serverless pay-per-token tier |
| 9 | **HuggingFace** | 🔴 Still failing | `meta-llama/Llama-3.1-8B-Instruct` | Unchanged since the 2026-10-11 regression — still gets `402 Payment Required` on the very first attempt, correctly fast-skipped as permanent. This is HuggingFace's own router billing, not a model-id or config issue. **Not fixable via config** — needs the user to either wait for the monthly free-credits reset, buy pre-paid credits, or subscribe to PRO |

**⚠️ Headline finding this round**: across the whole-chain test's 4 cascade
hits (3 scheduled themes + 1 fallback theme), **zero** produced a genuinely
valid haiku — every fallback provider failed every theme. The run's own
`haikus=1` count is misleading: that "1" came from `Fallback theme also hit
writer's block — using last raw attempt`, i.e. the engine's last-resort of
publishing whatever invalid text Gemini happened to return, not a real
success. Right now, if Groq (primary) ever has a bad day, **none** of the 8
fallback providers would reliably produce a valid haiku — three are
hard-blocked on billing/payment (Mistral, Cerebras, HuggingFace), one is
congested (OpenRouter), one just started hard-failing (Pollinations), one is
producing unparseable content (Gemini), one is hard-blocked on a stale
model id (Fireworks), and the last (Cohere) is currently missing on output
quality alone. This doesn't affect today's bot (Groq primary tested clean),
but the fallback safety net this system was built around is currently very
thin. Worth the user's attention sooner rather than later.

Removed entirely (tried, deliberately dropped — see git log for
`config.yml` around 2026-08-09/10 for the full reasoning):

- **OpenAI** — worked once the key was rotated, but $0 billing credits; not worth funding as a backstop when 6+ other providers already work for free
- **Together** — free credits exhausted
- **DeepSeek** — no free tier at all, real balance required
- **SambaNova** — requires a payment method on file even at $0 spend

Not wired in at all:

- **Cloudflare Workers AI** — different request/response shape, not
  OpenAI-compatible, would need real code changes plus an account ID we don't
  pass around
- **Ollama** (local) — GitHub Actions runners can't reach a home machine
  without a public tunnel (ngrok/Cloudflare Tunnel), which would make the
  daily run depend on that machine being powered on and online every morning

## The rules (hard-won, 2026-08-09/10)

1. **`reasoning_effort` is provider-specific, never send it blindly.**
   Reasoning models (Groq/Cerebras `gpt-oss-*`) will silently burn their
   entire `max_tokens` budget on hidden chain-of-thought and return **empty
   content** at default effort — looks like a dead API, not a config issue,
   unless you know to check `finish_reason`. Setting `reasoning_effort: low`
   fixes it. But sending that same parameter to Mistral or Cohere gets a hard
   `400`/`422` — they don't support `"low"`/`"medium"` at all. Solution: set
   `reasoning_effort` per-provider in `config.yml` (only where needed), never
   as a blanket default. See `providers[i]["reasoning_effort"]` in
   `_providers()`.

   **Caveat discovered 2026-11-08**: `_providers()` builds the `primary`
   slot with `"reasoning_effort": ai_config.get("reasoning_effort", "low")`
   — i.e. it **always** defaults to `"low"` for whatever is forced into
   `primary` via the Test AI Backend workflow's `ai_key_secret` override,
   regardless of whether that provider is actually a reasoning model. This
   doesn't affect the real fallback chain (each `ai.fallback` entry's own
   `reasoning_effort` is read from its own dict, which is `None` for
   Mistral/Cohere/OpenRouter/Pollinations/HuggingFace), but it does mean an
   **isolation test** of a non-reasoning provider can fail purely because of
   this default — e.g. Cohere's isolation test started getting a hard `422`
   ("reasoning_effort 'medium' and 'low' are not supported") once Cohere's
   API began strictly validating the param. Worth fixing in `_providers()`
   (e.g. only default `reasoning_effort` for primary when the model name
   matches a known reasoning-model pattern) — left for the user's call since
   it's a code change beyond a config/doc-only audit.

2. **A `400`/`401`/`402`/`404` from a provider is a config problem, not a
   flaky API — don't retry it 5 times.** `_is_permanent_failure()` matches
   on these (plus balance/quota-zero phrases) and breaks out of that
   provider's retry loop immediately, moving to the next provider. Without
   this, a single misconfigured provider wastes ~5x its own latency on every
   theme, every run, forever.

3. **Model IDs go stale fast — verify against the provider's live docs, not
   memory.** Every provider we manually configured a model for got it wrong
   at least once (Cerebras twice). When a provider 404s with "model not
   found" or similar, don't just guess a different name — fetch that
   provider's actual current model list.

4. **Error text can be misleading.** HuggingFace's 400 said "not supported by
   any provider you have enabled" — reads like an account setting is missing.
   It isn't; HF's router auto-selects across all providers by default. The
   real issue was the model just isn't hosted anywhere on their router. Read
   docs before acting on an error message's implied fix.

5. **`optional_key: true` exists for providers that work anonymously**
   (Pollinations). Don't skip a provider just because no secret is
   configured for it if its own docs say auth is optional.

6. **Testing burns real, finite quota.** Several providers (HuggingFace,
   Together, Fireworks' $1 credit) have small enough free allowances that a
   single afternoon of manual testing can exhaust them for the rest of the
   month. Prefer `--engine-only` test runs (below) over repeated live
   `daily.yml` triggers, and don't re-test a provider that already passed
   just to double-check.

   **Caveat discovered 2026-11-08**: dispatching every provider's isolation
   test concurrently (all at once, rather than one at a time) means several
   jobs hit the *same* shared secret simultaneously (every job's env block
   wires in all fallback keys, not just the one being isolated). This round
   that produced extra `429`s on Cohere/OpenRouter that look like genuine
   degradation but are really concurrency contention. Either accept that
   noise and note it in the write-up (as done this round), or space
   isolation-test dispatches out instead of firing all 9 at once.

7. **A GitHub Actions run "succeeding" (`conclusion: success`) does NOT mean
   haikus posted.** The runner intentionally marks a zero-haiku day as
   "complete" to avoid retry-spam — so no Actions failure notification ever
   fires on its own. The `state/run_log/` entry's `haikus_posted` count is
   the only reliable signal, plus the failure-alert email described below.

8. **`ai_key_secret` in Test AI Backend must be the repo *secret name*, not
   the `CBS_AI_KEY` env var it maps to.** The workflow does
   `secrets[inputs.ai_key_secret]` — pass `ai_key_secret="CBS_AI_KEY"` and it
   silently resolves to nothing (repo has no secret literally named that),
   logged as "no API key set" and easy to mistake for primary being broken.
   Primary Groq's actual secret is `GROQ_API_KEY` (see `daily.yml`'s env
   block) — pass `ai_key_secret="GROQ_API_KEY"` to test it in isolation.

9. **No request timeout is set on the OpenAI client — a stalled connection
   can hang a run indefinitely with zero log output.** `_generate()` builds
   `client = OpenAI(base_url=provider["base_url"], api_key=provider["api_key"])`
   with no `timeout=`. Observed during the 2026-10-25 audit: a Gemini
   isolation run fell through to Cohere, and a single retry to Cohere's API
   sat with no response and no error for 20+ minutes before the GitHub
   Actions run had to be cancelled manually — no timeout ever fired. The
   same gap exists in the real `daily.yml` run, so a provider that accepts
   the connection but never answers could, in theory, stall the whole daily
   run rather than fail fast into the next fallback. Not fixed as part of a
   config/doc-only audit — fixing it means adding an explicit per-request
   `timeout=` to the `OpenAI(...)` client in `plugins/engines/clambakesanta.py`,
   a code change left for the user's call.

   **Reproduced again 2026-11-15**: the whole-chain test (`ai_key_secret=""`)
   hung on the "Test engine" step for 30+ minutes with zero log output and had
   to be cancelled manually — no partial progress, no error, nothing written
   to the job log at all. This is now the second confirmed occurrence (see
   2026-10-25 above) of this exact failure mode, both times with zero evidence
   of which provider/request was stuck. This round's audit worked around it by
   relying on the bounded, one-provider-at-a-time isolation tests instead of
   the whole-chain test. The `timeout=` fix remains unapplied and is becoming
   a recurring cost (a lost ~30 min of Actions runtime each time it recurs) —
   worth raising in priority for the user's next code-touching session.

   **Reproduced a third time 2026-11-22**: this round avoided the whole-chain
   test entirely (per the above), but a single retry *within* a bounded
   Gemini isolation test still stalled for ~8.5 minutes with zero log output
   before finally returning a result — same silent-stall signature, just
   shorter this time because it happened to resolve rather than hang for the
   full job. Confirms the underlying no-`timeout=` gap isn't specific to the
   whole-chain test or to Cohere; it can hit any provider, in any mode, at any
   point. Still unfixed.

10. **This weekly audit doesn't require the `gh` CLI specifically — any
    GitHub Actions API access (e.g. the GitHub MCP tools available in a
    Claude Code cloud session) works the same way: trigger
    `workflow_dispatch` on `test_ai_backend.yml` with the same inputs, then
    read the run's job logs.** If `gh auth status` fails in whatever
    environment is running this check, that's not automatically a blocker —
    confirm there's no other path to the Actions API before giving up on
    testing.

    **Caveat discovered 2026-12-20**: `gh auth status` can report the token
    invalid ("Failed to log in... The token in GH_TOKEN is invalid") while
    `gh api`/`gh workflow run`/`gh run view` all work fine against the same
    token. Don't treat a failed `gh auth status` as proof of no access —
    actually try `gh workflow list` or `gh api user` before concluding the
    environment can't test.

11. **A `workflow_dispatch` run can sit in `queued` with no runner ever
    assigned, indefinitely — a GitHub-side queueing glitch, not an engine or
    provider problem.** Observed 2026-12-20: a "Test AI Backend" run stayed
    `status=queued`, `runner_name=null` for 30+ minutes while other workflows
    on the same repo (Weekly Report, Daily Haiku Generation) completed
    normally around it. Cancelling it (`gh run cancel`) and re-dispatching an
    identical run picked up a runner within seconds. If a run's `createdAt`
    and `updatedAt` are identical and its job `status` is still `queued`
    after a few minutes, don't keep waiting on that run — cancel and retry
    once before assuming something deeper is wrong.

## How to test

**Never trigger `daily.yml` (the real "Daily Haiku Generation" workflow) just
to test a provider** — a successful run posts to Mastodon, Bluesky, Tumblr,
Telegram, WordPress, and emails every subscriber. Use one of these instead:

### 1. Test one specific provider (safe, no posting)

Actions → **Test AI Backend** → Run workflow, or:

```bash
gh workflow run "Test AI Backend" --ref main \
  -f ai_key_secret="CEREBRAS_API_KEY" \
  -f ai_base_url="https://api.cerebras.ai/v1" \
  -f ai_model="gpt-oss-120b"
```

Forces that provider as `primary` via `CBS_AI_KEY`/`CBS_AI_BASE_URL`/
`CBS_AI_MODEL`, runs `python run.py --force --regenerate --engine-only`
(engine only — every adapter is skipped, nothing is posted or emailed
anywhere), and logs pass/fail per theme.

### 2. Test the whole fallback chain for real

Same workflow, leave `ai_key_secret` blank:

```bash
gh workflow run "Test AI Backend" --ref main -f ai_key_secret=""
```

Every fallback secret is already wired into that workflow's env block, so
`config.yml`'s `ai.fallback` list runs exactly as it would on the real daily
run — except primary (Groq) is intentionally unset, so it skips straight to
the fallback chain. Useful for confirming the cascade order and catching a
newly-broken provider.

### 3. Test a provider that needs no key, fully locally

If a provider works anonymously (like Pollinations), you don't need GitHub
Actions at all:

```bash
python3 -c "
from openai import OpenAI
client = OpenAI(base_url='https://text.pollinations.ai/openai', api_key='')
resp = client.chat.completions.create(
    model='openai',
    messages=[{'role':'user','content':'Say OK'}],
    max_tokens=20,
)
print(resp.choices[0].message.content)
"
```

### Reading the results

```bash
gh run view <run-id> --log 2>&1 | grep -iE "Haiku OK|Run complete|API error via|Skipping provider|exhausted|permanent"
```

- `Haiku OK` — that theme succeeded, whichever provider is named in the
  preceding `Valid haiku via '<name>'` line
- `Skipping provider 'X' — no API key set` — that secret isn't configured
  (or is empty)
- `Provider 'X' failure looks permanent` — fast-skipped, see the rules above
- `Provider 'X' exhausted after 5 attempt(s)` — retried the full 5x, still
  no valid haiku (either persistent transient errors or repeated syllable
  mismatches)
- `Run complete | ... adapters_ok=[]` — confirms nothing was posted
  (`--engine-only` did its job)

## How to add a new provider

1. Get an API key (or confirm the provider works anonymously).
2. Find its OpenAI-compatible base URL and a plain (non-reasoning) model ID
   from its **current** docs — don't reuse an ID from memory or an old
   example.
3. Add a GitHub secret: `gh secret set YOUR_PROVIDER_API_KEY --repo SoylentAquamarine/clambakesanta`
4. Add an entry to `config.yml` → `ai.fallback`:
   ```yaml
   - name: yourprovider
     base_url: https://api.yourprovider.com/v1
     key_env: YOUR_PROVIDER_API_KEY
     model: some-plain-instruct-model
     # reasoning_effort: low   # only if it's a reasoning model
     # optional_key: true      # only if it works without a key
   ```
5. Wire the secret through as an env var in **both**
   `.github/workflows/daily.yml` and `.github/workflows/test_ai_backend.yml`
   (search for the existing `CEREBRAS_API_KEY` lines in each — copy the
   pattern).
6. Test it in isolation (method 1 above) before trusting it in the chain.

## Where things live

| What | File |
|---|---|
| Provider cascade + retry logic | `plugins/engines/clambakesanta.py` — `_generate()`, `_providers()`, `_is_permanent_failure()` |
| Provider chain config | `config.yml` — `ai.model` (primary), `ai.fallback` (rest) |
| Engine-only test mode | `run.py` — `--engine-only` flag |
| Safe provider testing workflow | `.github/workflows/test_ai_backend.yml` |
| Real daily run (has posting side effects) | `.github/workflows/daily.yml` |
| Zero-haiku failure alert | `framework/alerts.py`, called from `framework/runner.py` when `not haikus` |

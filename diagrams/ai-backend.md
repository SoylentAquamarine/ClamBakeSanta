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

| # | Provider | Status (as of 2026-12-27) | Model | Notes |
|---|---|---|---|---|
| 1 | **Groq** (primary) | ✅ Working | `openai/gpt-oss-20b` | Unchanged — isolation test (forced via `GROQ_API_KEY`) resolved 4/4 themes directly on primary, clean run, no retries needed beyond the usual occasional syllable-mismatch/empty-content auto-retry |
| 2 | **Mistral** | ❌ Still failing | `mistral-small-latest` | Unchanged from last round — every attempt this round (both forced-primary and natural fallback slot, 5 cascade hits) still gets the same immediate `402 "You need a subscription to access this API."` first seen 2026-12-20. Confirms that wasn't a one-off: looks like a settled account/billing state, not fixable via config. **Recommendation for the user**: check the Mistral console for free-tier eligibility on this key |
| 3 | **Cohere** | ❌ Still fully failing | `command-r7b-12-2024` | Unchanged from last round — HTTP 200 on every one of 20 attempts (4 cascade hits × 5) this round too, zero passed syllable validation (mostly "got unknown", some wrong counts like 3-6-5/4-8-5/5-6-5). Confirms last round's regression wasn't a blip — still output-quality variance, not an API/config issue, not fixable via config |
| 4 | **Cerebras** | ❌ Still blocked | `gpt-oss-120b` | Unchanged since 2026-08-17 — every call this round still returns `402 payment_required`, fast-skipped correctly as permanent. Still no payment method on file. Not fixable via config |
| 5 | **OpenRouter** | ⚠️ Still unreliable | `google/gemma-4-31b-it:free` | Unchanged — `429 "Provider returned error"` / `"Rate limit exceeded: free-models-per-min"` on every attempt across every cascade hit this round, exhausted 5/5 every time. Congested shared `:free` pool, not fixable by retrying |
| 6 | **Pollinations** | 🟡 Status improved, still not reliable | `openai` | **Status change from last round's "🔴 400 Invalid model or alias"**: that breakage is gone — every attempt this round got a clean `HTTP 200 OK` from the `openai` alias again, so the server-side alias resolution issue from 2026-12-20 appears to have resolved itself upstream. However it still isn't producing a dependable haiku: syllable validation failed on most attempts this round ("got unknown", plus near-misses like 5-7-6 and 5-7-4), and one cascade hit tripped Pollinations' own anonymous-tier limit (`402 "Free limit reached: 1 reply every 45 seconds per network"`) after rapid retries — expected behavior for `optional_key: true` anonymous use, not a bug. Net: healthier than last week, but still not something to count on. Not fixable via config |
| 7 | **Gemini** | 🔴 Still failing | `gemini-3.8-flash` | Unchanged in substance from last round — this round's 5 cascade hits got a mix of genuine `429` rate-limiting (and one `503`) plus the same "got unknown" unparseable-content pattern on the calls that did return 200. Still consistent with rule 1's "spent the token budget on hidden reasoning" theory for Gemini 3's thinking models. No new evidence gathered this round on the `thinking_config`/`thinking_budget` question — `ai.google.dev` remains unreachable from this session's network (`ENOTFOUND`), so this is still unverified against live docs. **Needs the user's manual action** (unchanged): check Gemini's current docs for `thinking_config`/`thinking_budget` on `gemini-3.8-flash` from a network path that can reach `ai.google.dev` |
| 8 | **Fireworks** | 🔴 Still failing — root cause now confirmed | `accounts/fireworks/models/gpt-oss-120b` | Unchanged symptom (`404 "Model not found, inaccessible, and/or not deployed"` on every attempt), but the root cause is no longer a mystery: `fireworks.ai` itself is still unreachable from this session (`ENOTFOUND`), but a web search of Fireworks' own model-catalog page and docs (cached/indexed copies, reachable via search) show `gpt-oss-120b` now listed with **`Serverless: Not Supported`** — it has moved to on-demand dedicated-GPU deployment only, not Fireworks' pay-per-token serverless tier. That's a structural change, not a stale model string to swap. Fireworks' current serverless catalog highlights other models (e.g. GLM-5.3, Kimi K3) but their free-tier/pricing status wasn't confirmed here, so no replacement model id was guessed per rule 3. **Needs the user's manual action**: check the Fireworks dashboard/pricing page for a model that is both currently serverless *and* within the free/low-cost tier before changing `config.yml`'s model id for this entry |
| 9 | **HuggingFace** | 🔴 Still failing | `meta-llama/Llama-3.1-8B-Instruct` | Unchanged since the 2026-10-11 regression — still gets `402 Payment Required` on the very first attempt, correctly fast-skipped as permanent. This is HuggingFace's own router billing, not a model-id or config issue. **Not fixable via config** — needs the user to either wait for the monthly free-credits reset, buy pre-paid credits, or subscribe to PRO |

**⚠️ Headline finding this round**: same thin safety net as last round.
Across this round's cascade hits, **zero** fallback provider produced a
genuinely valid haiku — the run's own `haikus=1` count is again misleading,
coming from `Fallback theme also hit writer's block — using last raw
attempt`, not a real success. If Groq (primary) ever has a bad day, still
**none** of the 8 fallback providers would reliably produce a valid haiku:
three remain hard-blocked on billing/payment (Mistral, Cerebras,
HuggingFace), one is congested (OpenRouter), one is hard-blocked on a
confirmed structural change upstream (Fireworks, no longer serverless), two
are producing unparseable/mismatched content (Gemini, Pollinations — though
Pollinations' outright model-alias breakage did resolve this round), and the
last (Cohere) is still missing on output quality alone. Doesn't affect
today's bot (Groq primary tested clean again), but worth the user's
attention sooner rather than later — this is now the second straight round
with a fully thin fallback net.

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

   **Reproduced a fourth time 2026-12-27**: the whole-chain test
   (`ai_key_secret=""`) stalled again — job `in_progress` with **zero log
   output at all** for 17+ minutes, cancelled manually (`gh run cancel`).
   Worked around it the same way as 2026-11-15: skipped the whole-chain test
   and got equivalent (in fact more complete) signal from a single isolation
   test instead — see the new tip at the end of "How to test" below. Still
   unfixed; now four confirmed occurrences.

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

### Tip: one isolation dispatch can substitute for the whole-chain test

**Discovered 2026-12-27**: dispatching method 1 (forcing one fallback
provider, e.g. Mistral, into `primary` via `ai_key_secret`) doesn't *only*
test that provider — the Test AI Backend workflow wires every fallback
secret into its env block regardless of which `ai_key_secret` you pass, so
after the forced-primary provider fails/exhausts, the run falls through the
*real* `ai.fallback` chain exactly as method 2 would, just with one extra
provider (whichever was forced into primary) tried first. If method 2
(blank `ai_key_secret`, see rule 11's stall) hangs or you want to avoid
risking it, dispatching method 1 against any already-broken fallback
provider gets you the same whole-chain signal for free, bounded by that
one run. Used this round to work around the 2026-12-27 stall (see rule 9)
and it gave a complete picture of all 8 fallback providers in a single
~14-minute run.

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

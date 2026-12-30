# ClamBakeSanta: review and to-do

Written 29 December 2026 for Steve and Claude Code. The older list is [TO-DO.md](../TO-DO.md).

**Nothing here is approved to build yet.** The order is: review, Steve picks, then fix. Use the strongest model offered under `/model` for the review.

## The list

- [ ] **1. Review how the machine works.** It was put together quickly and feels rickety. See [The machine](#1-the-machine)
- [ ] **2. Review all the code.** See [The code](#2-the-code)
- [ ] **3. Fix the email problems.** See [Email](#3-email)
- [ ] **4. Tidy the file structure.** See [Files](#4-files)
- [ ] **5. Make the website and GitHub page tell the truth.** See [What visitors see](#5-what-visitors-see)
- [ ] **6. Talk about:** new outlets, and haikus on pictures. See [To talk about](#6-to-talk-about)

## Rules for whoever works on this

1. **Never post by accident.** The bot is live. Don't run `daily.yml`, `broadcast.yml`, `backfill_wordpress.yml`, `update_about_pages.yml`, or any `test_*.yml` except `test_ai_backend.yml`. With real credentials set, `python run.py` posts too. The safe command is `python run.py --force --regenerate --engine-only`.
2. **Don't burn the free AI quota.** Test with fake responses where possible.
3. **Never print, copy or commit a key, password or subscriber address.** The repo and its Actions logs are public.
4. **Never rewrite Git history.**
5. Trust the code when it and the documents disagree, and list the disagreement.
6. Commit with Steve's GitHub no-reply address.

---

## 1. The machine

### How it works now

```mermaid
flowchart LR
    A[GitHub timer] --> B[Pick themes] --> C[AI writes haikus] --> D[Check 5-7-5]
    D --> E[Post to 7 outlets, one after another] --> F[Save the record to GitHub]
```

All of it is one job. The record is saved once, at the very end.

### What is good, and should stay

- **Source, engine and outlets are separate plugins.** That is the right design. An outlet can be added without touching the rest.
- One outlet failing doesn't stop the others.
- The day's haikus are kept, so every outlet gets the same ones.
- It costs nothing to run.

### Why it is rickety

| Weak spot | What happens |
|---|---|
| **Making, posting and recording are one job** | If saving fails at the end, the haikus are out but nothing remembers it. The next run could post them all again |
| **The day is one checkbox** | It is marked done even if an outlet failed. A failed outlet isn't retried. December's logs show Telegram failing on the 5th, 12th and 19th, and Mastodon on the 18th |
| **One chance a day, on a timer that can't be trusted** | GitHub says scheduled jobs [can be delayed or dropped](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) when it is busy, above all at the start of an hour. Ours is set for exactly 09:00 UTC. In late December it finished hours later, between about 15:00 and 20:00 UTC. There are no haikus for 1 or 14 December |
| **It watches itself** | The alert email is sent from inside the same job. If the job never starts, nobody hears about it. The separate daily check runs around 9 AM Eastern, usually before the late job has run |
| **One AI service carries it** | In the 27 December audit none of the eight backups gave a valid haiku |
| **Git is the database** | Several jobs write to `main`. None waits for another or pulls before pushing |
| **No tests** | Every change is tried on the live bot |

### Suggested shape

**Built on 30 December 2026:** make, post and check, with a record of every post in `state/sent/`. The daily job runs four times a day, and `check_day.yml` looks at the result in the evening. The weak spots above about one job, one checkbox, one chance, Git and tests describe how it was before. Still open: one AI service carries it.

The same plugins, cut into three small steps that each save their work before the next begins:

1. **Make.** Pick themes, write and check the haikus, save them. No posting.
2. **Post.** Look at a list of every haiku and outlet. Send only what isn't marked sent, and mark each one straight away.
3. **Check.** From outside, later in the day: is everything marked sent? If not, say what is missing.

Then it is safe to run several times a day. A late, dropped or half-finished run is simply caught up by the next one. A post sent just before a crash can still be repeated once, so check with the outlet where it allows that.

- [ ] Confirm or correct the table above
- [ ] Compare the suggestion with simpler choices, such as keeping one job but saving after each outlet
- [ ] Decide where it should run: GitHub at a quieter minute and several times a day, Cloudflare, or a machine at home
- [x] An honest weekly report that says what failed (30 December 2026)
- [ ] A practice mode that shows what would be posted, with no way to post
- [x] Tests for "never post twice" (`tests/test_make_post_check.py`)
- [ ] Tests for theme picking and syllable counting

## 2. The code

Read every Python file and all 19 workflows. Confirm or reject each of these. They come from reading, not from running it.

- [ ] It can publish a haiku with the wrong count: if the fallback theme fails too, the last failed attempt is used (`_generate_fallback`)
- [ ] The backup AI services need sorting out: at least one that really works, and the dead ones removed. See [ai-backend.md](../diagrams/ai-backend.md)
- [ ] The haikus sound alike. "Soft" and "bright" each appear in about two-thirds of the last 60 days. Only opening lines are checked for repeats
- [ ] Only the first dictionary pronunciation of a word is counted (`haiku_validator.py`)
- [ ] `test_ai_backend.yml` sends whichever secret is named to whatever address is typed in. Use a fixed list
- [ ] Error messages go to public logs and files. Check that nothing private can end up in them
- [ ] Library versions aren't pinned
- [ ] Outlets share a lot of copied code: formatting, waiting, saving IDs
- [ ] Is Mastodon's zero likes in eight months real, or a counting fault?
- [ ] Dates: daylight saving, midnight, New Year
- [ ] Anything else: bugs, silent failures, needless complication

**Deliver** `docs/CODE-REVIEW.md` on its own branch with a pull request, not merged. A half-page summary in plain words, then findings with the worst first. For each: what is wrong, file and line, what could happen, how it was checked, the smallest good fix, and its size. Then what is good, a suggested order, and questions for Steve.

## 3. Email

- [ ] **New subscriber addresses would still go into this public repo.** Move the list somewhere private before inviting anyone. Done 29 December 2026: the owner's address is out of the list and comes from a secret. Steve decided the old copies can stay in the history
- [x] **A full address is printed to the public log** when sending to it fails (`email_list.py`). Fixed 29 December 2026
- [ ] **Anyone can sign up someone else** by faking the From line. Ask for a confirming reply first
- [ ] **A damaged list counts as empty,** so the next change could wipe it (`check_subscriptions.py`)
- [ ] **A request can be lost.** Mail is marked as read before the change is saved
- [ ] The README and [subscription-status.md](subscription-status.md) call the sign-up code a placeholder. It is real code now. Test it, then correct them

## 4. Files

- [ ] Scripts at the top level (`run.py`, `check_engagement.py`, `check_subscriptions.py`, `weekly_report.py`, `update_about.py`) and in `scripts/`: one place for all
- [ ] Nine `test_*.yml` workflows. `test_adapter.yml` may already cover most of the single-outlet ones
- [ ] Left over: `dir.txt`, the old `daily_holidays.py` source, and Reddit settings with no Reddit outlet
- [ ] `docs/` is both the website and the project notes. Separate them, or say clearly which is which
- [ ] `state/` and `docs/archives/` grow by several files every day. Plan for years
- [ ] A `CLAUDE.md`, already asked for in TO-DO item 6

Moving files must not break the live job, so do it after there are tests.

## 5. What visitors see

The website, the About page, the README and the GitHub description should show what the project really is. Today some of it is out of date:

| It says | Really |
|---|---|
| Haikus come from GitHub Models, GPT-4o-mini | That service closed in July 2026. It is Groq now, with backups |
| Nine platforms | Seven outlets, counting the website and email |
| Three haikus a day | It varies, up to six |
| Runs at 8 AM (website) or 5 AM (About page) Eastern | It is set for 09:00 UTC and often runs hours later |
| No double-posting | Not guaranteed, see [The machine](#1-the-machine) |
| Posted everywhere simultaneously | One after another |
| Engagement feeds back into new haikus | Check. The generator only looks at recent opening lines |

- [ ] Say it once in one place and build the other pages from that
- [ ] Lead with what it is and today's haiku, then how it works, honestly, including that an AI writes the poems
- [ ] Correct the GitHub description and the pages in `docs/blueprints/` too
- [ ] Do the facts soon. Describe the new design only after it is built

## 6. To talk about

### New outlets

| Outlet | Fit | Catch |
|---|---|---|
| **Standard.site** | Best. [Blog-style posts](https://atproto.com/blog/standard-site-bluesky-timeline) on Bluesky's network. The daily digest already does best on WordPress | A new kind of record to write |
| **Threads** | Biggest audience. Free, no review for your own account | The login expires every 60 days and must be renewed |
| **Write.as** | Quiet blogs for writers. [Posting by program](https://developers.write.as/docs/api/) is supported | Check its rules on automatic posts |
| **Discord** | Already written, switched off | Needs a server |
| **Moltbook** | A network for AI bots | A novelty. Had a serious security hole |

**Not worth it now:** Reddit [stopped taking new API requests](https://www.cpomagazine.com/digital/reddits-2026-api-changes-what-enterprise-data-and-privacy-teams-need-to-know/) in October 2026. Digg's relaunch closed. Nostr is very small. Farcaster is unsettled.

### Haikus on pictures

Each haiku on a simple picture card. It may get more notice than plain text, and it opens up:

- **Pixelfed:** small, friendly, and close to Mastodon's way of posting
- **Instagram:** large. Needs a business or creator account, and a login renewed every 60 days
- **Pinterest:** posts stay [visible only to you](https://developers.pinterest.com/docs/key-concepts/access-tiers/) until Pinterest approves the app

To decide: who makes the pictures. Drawn by our own code (free, always the same style) or by an AI (more variety, more that can fail).

### Before adding any of these

The machine comes first. Every new outlet makes a rickety machine more rickety.

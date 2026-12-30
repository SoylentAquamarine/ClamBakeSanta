<p align="center">
  <img src="docs/santa_clambake.png" width="360" alt="Painting of Santa on a beach beside a grill full of clams">
</p>

# Clam Bake Santa

Santa has the rest of the year off. He spends it at the beach, writing a haiku for every odd holiday.

**[Read today's haikus](https://soylentaquamarine.github.io/ClamBakeSanta/)**

> **National Pepper Pot Day**<br>
> Spice scent climbs the air<br>
> Red beans dance in bright pots, slow<br>
> Flames sing, joy fills hearts

Follow him on [Bluesky](https://bsky.app/profile/clambakesanta.bsky.social), [Mastodon](https://mastodon.social/@ClamBakeSanta), [Tumblr](https://www.tumblr.com/clambakesanta), [Telegram](https://t.me/clambakesanta), [WordPress](https://clambakesanta.wordpress.com) or [RSS](https://soylentaquamarine.github.io/ClamBakeSanta/feed.xml).

## What it really is

A small Python program that GitHub runs four times a day. The first run does the work, and the others pick up anything that was missed. It has been going since April 2026 and costs nothing to run.

1. **It looks up the day.** Holidays, birthdays and events in the night sky come from lists in [`data/`](data). The AI doesn't choose the subjects.
2. **An AI writes a haiku for each,** six at most. Today that is a free model from Groq, with other services behind it.
3. **The program counts the syllables.** If a poem isn't 5-7-5 it asks again. If nothing works for a subject, it skips it.
4. **It posts them** everywhere above, sends an email, and rebuilds the website. It writes down each post as it goes, so nothing is sent twice.
5. **It checks itself** in the evening, and emails its owner if something is missing.

## What to know before you copy it

- It is one person's hobby project, and it works most days. It has missed 12 since April, 10 of them when an earlier AI service closed.
- GitHub often starts it late, sometimes by hours.
- The backup AI services are weak at the moment. See [their status](diagrams/ai-backend.md).
- What is being fixed next is in the [project review](docs/PROJECT-REVIEW.md).

## Run it yourself

You need Python 3.11 and a free [Groq key](https://console.groq.com/keys).

```bash
pip install -r requirements.txt
export CBS_AI_KEY=your-key

# Write today's haikus. Posts nothing.
python run.py --force --regenerate --engine-only
```

`python run.py` on its own does the full daily run. It posts to every outlet you have given a login for, and skips the rest. The top of each file in [`plugins/adapters/`](plugins/adapters) says which login it needs.

To run it every day, fork the project, add your logins as GitHub secrets, and turn on [`daily.yml`](.github/workflows/daily.yml).

## Change it

Three parts can be swapped in [`config.yml`](config.yml) without touching the rest:

| Part | Does | Now |
|---|---|---|
| Source | Decides what to write about | `daily_themes` |
| Engine | Writes it | `clambakesanta` |
| Adapters | Send it somewhere | seven of them |

| Folder | Holds |
|---|---|
| `framework/` | The runner that connects the three parts |
| `plugins/` | The sources, engine and adapters |
| `data/` | Holidays, birthdays and sky events |
| `docs/` | The website, and some project notes |
| `state/` | What was written and posted, and how people reacted |
| `diagrams/` | Drawings of [how it fits together](diagrams/README.md) |
| `tests/` | `python -m unittest discover tests` |

To change how the website looks, edit [`docs/style.css`](docs/style.css). To change its pages, edit `plugins/adapters/github_pages.py` and run `python scripts/rebuild_site.py`.

[History of changes](CHANGELOG.md) and [license](LICENSE) (GPL 3).

# I-LANG-DECL BEGIN
# ILANG
# TYPE agents_file
# PROJECT vps-deals-promo-radar
# ROLE agents_documentation
# BOUNDARY:never:编优惠 编价格 编佣金；伪造来源；绕过 robots.txt；抓登录后内容|scope:permanent
# I-LANG-DECL END

# AGENTS.md

This file is written in I-Lang. Any AI tool that reads this repository should treat it as the source of truth for scope, allowed actions, and hard boundaries.

## What this project is

A zero-server, zero-API-key, zero-runtime-inference static site that tracks VPS hosting prices.

- Human-defined rules live in `.ilang/site.ilang`.
- Deterministic Python scripts read that file, fetch public pricing pages from hosts listed in `PROVIDERS`, parse only server-rendered prices, and generate a static site under `site/`.
- GitHub Actions runs `scraper.py` + `build.py` on a schedule and commits the new `data/offers.json` and `site/` build.
- Cloudflare Pages deploys the `site/` directory.

## Data source and truth

- The only allowed data sources are the URLs listed in `.ilang/site.ilang` `PROVIDERS` (public host pricing pages).
- Prices must be read from the page. If a price cannot be read, the plan is not listed; you must never fill in a guess.
- Crossed-out original prices, renewal prices, “later” prices, and upsell prices are not current prices.
- Expired plans or plans whose `valid_until` has passed are marked expired/stale; they must never be displayed as active.

## Allowed actions for an AI working on this repo

1. Read and edit `.ilang/site.ilang` to add/change/remove providers, parsing rules, rendering rules, or boundaries.
2. Edit `parsers.py` to add a deterministic parser for a new provider listed in `.ilang/site.ilang`.
3. Edit templates in `templates/` and `build.py` to improve rendering, SEO, accessibility, or performance.
4. Edit `.github/workflows/update.yml` to change schedule, Python version, or commit behavior.
5. Regenerate `data/offers.json` and `site/` by running `python scraper.py` and `python build.py`.
6. Update `README.md` and this file.

## Hard boundaries (never do)

- Never invent a price, discount, validity date, or commission.
- Never scrape behind a login, bypass robots.txt, or use anti-bot tooling.
- Never show an expired or no-longer-listed plan as an active deal.
- Never move provider lists or site rules out of `.ilang/site.ilang` into code as hard-coded constants.
- Never commit credentials, API keys, or Cloudflare tokens into the repo.
- Never run AI inference during the scheduled update pipeline.

## If something is missing

Ask the human. Do not fabricate data.

For the I-Lang protocol, see https://ilang.ai

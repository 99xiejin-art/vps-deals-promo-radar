# vps-deals-promo-radar

A zero-cost, self-updating VPS price tracker.

**Live site: https://vps-price-radar.pages.dev**

Brand: **VPS Deals** — a niche tracker for VPS hosting offers (9 hosts, ~91 verified plans) that anyone can check in one place, with every price traceable to the host's own pricing page. First-party channel is this GitHub repository and the site itself; no paid ads, no brand bidding.

Every price on the site is read directly from the host's own public pricing page by a deterministic Python pipeline that runs every 6 hours on GitHub Actions. No invented discounts, no stale estimates, no runtime AI, no API keys, no server.

## How it works

1. `scraper.py` reads `.ilang/site.ilang` for the provider list and parsing rules.
2. It fetches each provider's public pricing page, respects `robots.txt`, and parses only server-rendered prices.
3. Results are saved to `data/offers.json` with full provenance (source URL, fetched time, notes).
4. `build.py` reads the same config file and renders a static site into `site/`.
5. `.github/workflows/update.yml` runs the scraper + builder on a schedule and commits the output.
6. Cloudflare Pages deploys `site/`.

## Run locally

```bash
# 1. (optional) create a virtual environment
python -m venv .venv && source .venv/bin/activate

# 2. fetch prices
python scraper.py

# 3. build the site
python build.py

# 4. preview
python -m http.server 8000 --directory site
```

No dependencies outside the Python standard library.

## Repository layout

```
.ilang/site.ilang          # Site rules: brand, providers, fields, update frequency
scraper.py                 # Fetch and parse public pricing pages -> data/offers.json
build.py                   # Render static site from data/offers.json -> site/
/templates                 # HTML/CSS/SVG templates
site/                      # Generated static site
AGENTS.md                  # I-Lang rules for AI tools working on this repo
```

## Provider list

Providers are declared in `.ilang/site.ilang` under `::MODULE{PROVIDERS}`. The format is:

```
name | homepage | source-url-1 | source-url-2 | parse:parser-name | affiliate:url
```

To add a provider, add a line there and implement `parse_<name>` in `parsers.py`. The pipeline will pick it up on the next run.

## Data rules

- A plan is only listed if a current price can be read from the official page.
- Crossed-out original prices, renewal prices, and upsell prices are not treated as current prices.
- Plans whose validity date has passed are marked expired/stale, never active.
- If a provider's page returns no verified price, its provider page stays live and explains why, with no fabricated numbers.

## License

MIT

---

Site rules are described in I-Lang: see `.ilang/site.ilang`. Protocol documentation: https://ilang.ai

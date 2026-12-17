# Mercora Noon Crawler

Standalone Scrapy crawler for **Noon.com UAE (`ae`, `AED`)**, built with `uv`, `Scrapy`, `curl_cffi` (`AsyncSession`), and `Redis`.

- **Phase 1 (`category_urls`)**: Discovers product SKUs and canonical URLs from Noon's catalog search API and optional leaf subcategories, pushing deduplicated targets to Redis.
- **Phase 2 (`products`)**: Consumes targets from Redis (or CLI/JSONL inputs), scrapes product details from Noon's product API (with HTML JSON-LD fallback), and pushes normalized listings to `mercora:scraped_listings_queue`.

For detailed API endpoints, Redis keys, and payload schemas, see [docs/NOON_CRAWLER.md](docs/NOON_CRAWLER.md).

---

## Setup

Run from the Scrapy project directory (`noon/`):

```bash
cd noon
uv sync
```

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `MERCORA_PROXY_AE` | `None` | Proxy URL template; supports `{session_id}` placeholder (e.g. `http://user-session-{session_id}:pass@host:port`) |
| `REDIS_HOST` | `localhost` | Redis server hostname |
| `REDIS_PORT` | `6379` | Redis server port |
| `REDIS_DB` | `0` | Redis database index |

---

## Running Spiders

All commands run from `noon/`:

```bash
# List available spiders
uv run scrapy list

# Phase 1: Discover product URLs/SKUs
uv run scrapy crawl category_urls -a countries=ae -a categories=electronics -a max_pages=15 -a subcategories=false

# Phase 1: Local dry run without Redis
uv run scrapy crawl category_urls -a countries=ae -a categories=small_appliances -a max_pages=2 -a save_to_redis=false -O data/discovered.jsonl

# Phase 2: Consume Redis queue
uv run scrapy crawl products -a countries=ae -a from_redis=true -a limit=100 -a idle_timeout=30

# Phase 2: Re-queue uncrawled discovered SKUs before consuming
uv run scrapy crawl products -a countries=ae -a from_redis=true -a recover=true

# Phase 2: Local smoke test (skip Redis, export JSONL)
uv run scrapy crawl products -a sku=N70105592V -s SAVE_TO_REDIS=False -O data/smoke.jsonl

# Concurrent Phase 1 + Phase 2 (separate terminals)
# Terminal 1:
uv run scrapy crawl category_urls -a countries=ae -a max_pages=10
# Terminal 2:
uv run scrapy crawl products -a countries=ae -a from_redis=true -a idle_timeout=60

# Always-On Daemon Mode (48h max lifecycle, polls every 2s, 180s idle seen-memory reset)
uv run scrapy crawl category_urls
uv run scrapy crawl products

# Trigger a daemon sweep via Redis control plane:
redis-cli RPUSH mercora:noon:start_url '["ae","sa"]'
```

---

## Configuration

`noon/noon/settings.py` is the single source of truth for:
- **Markets & Catalog**: `COUNTRIES`, `DEFAULT_COUNTRIES`, `CATEGORIES`, `MAX_PAGES_PER_CATEGORY`, `ITEMS_PER_PAGE`, `MAX_CONSECUTIVE_EMPTY_PAGES`, `CRAWL_SUBCATEGORIES`, `QUEUE_IDLE_TIMEOUT`
- **HTTP & Proxy**: `TWISTED_REACTOR` (`AsyncioSelectorReactor`), `CURL_CFFI_IMPERSONATE = "chrome"`, `PROXY_ENV_VAR = "MERCORA_PROXY_AE"`, `PROXY_ROTATE_EVERY = 50`, `DOWNLOAD_TIMEOUT = 15`, `AutoThrottle`, and `RetryMiddleware`
- **Redis & Ingestion**: `SAVE_TO_REDIS`, `PUSH_TO_BACKEND_QUEUE`, `REDIS_HOST`, `REDIS_PORT`, `REDIS_DB`, `REDIS_KEY_PREFIX`, `BACKEND_QUEUE_KEY`

---

## Testing

```bash
cd noon
uv run pytest -v
uv run scrapy list
```

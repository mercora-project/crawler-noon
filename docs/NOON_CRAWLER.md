# Noon.com Crawler Technical Reference

> **Global Standard**: Follows [docs/CRAWLER_BLUEPRINT.md](../../docs/CRAWLER_BLUEPRINT.md).

Standalone Scrapy project for **Noon.com UAE (`ae`, `AED`, `StoreId: bf2c2d7e-d7bb-5817-a753-635524d44e67` via `get_store_id("noon", "ae")`)**. All configuration lives in [`noon/settings.py`](../noon/settings.py).

---

## 1. Two-Phase Architecture & Endpoints

### Phase 1: `category_urls` (`CategoryUrlSpider`)
- **Catalog Search API**: `GET https://www.noon.com/_svc/catalog/api/v3/u/search?q=<query>&limit=<limit>&page=<page>` with headers `X-Platform: web`, `X-Locale: en-ae`, `Accept: application/json`.
- **Subcategory Discovery** (`CRAWL_SUBCATEGORIES = True` / `-a subcategories=true`): Fetches `https://www.noon.com/uae-en/<path>/` HTML and extracts leaf category slugs via `parse_subcategory_links()`.
- **Pagination Guards**: Chains `scrapy.Request`s until empty, `MAX_PAGES_PER_CATEGORY` (`100`) is reached, or `MAX_CONSECUTIVE_EMPTY_PAGES` (`2`) consecutive pages yield 0 new SKUs.
- **HTML Fallback**: `parse_category_html_fallback()` in `noon/parsers.py` is available for `application/ld+json` `ItemList` and PDP link extraction.
- **Configured `CATEGORIES` (`noon/settings.py`)**:

| Category ID | Name | Path | Query |
| :--- | :--- | :--- | :--- |
| `electronics` | Electronics & Mobiles | `electronics-and-mobiles` | `electronics` |
| `mda_clp` | Major Domestic Appliances (MDA) | `home-and-kitchen/home-appliances-31235/large-appliances` | `large appliances` |
| `small_appliances` | Small Appliances | `home-and-kitchen/home-appliances-31235/small-appliances` | `small appliances` |

### Phase 2: `products` (`ProductDetailSpider`)
- **Product API**: `GET https://www.noon.com/_svc/catalog/api/v1/product/{sku}` with headers `X-Platform: web`, `X-Locale: en-ae`, `Accept: application/json`.
- **HTML Fallback**: On `404` or invalid JSON only, requests `https://www.noon.com/uae-en/product/{sku}/p/` (or discovered `url`) and parses `application/ld+json` `Product` / `BreadcrumbList` via `parse_product_html_fallback()`. Returns `None` on empty/blocked HTML.
- **Fields Extracted**: `brand` (normalized), `model_number` / `mpn`, `gtin` / `ean_or_upc`, `family_id`, `express_delivery` (`"fbn"` or `"express"` in offer `flags`), `rating`, `rating_count`, `feature_bullets`, `discount_percent`, and `variant_dimensions` (`color`, `storage`, `ram`, `screen_size`, `regional_spec`).
- **Redis Streaming & Recovery**:
  - Pops batches of `16` items from `mercora:noon:ae:urls_to_crawl` via non-blocking `signals.spider_idle` until `-a limit` or `QUEUE_IDLE_TIMEOUT` (`30.0s`) expires.
  - Backfill (`SDIFF(discovered_skus, crawled_skus)`) only runs when `-a recover=true` is explicitly passed.
  - Falls back to `-a input_file=...` or `data/discovered_urls.jsonl` when Redis is unavailable and `from_redis` is not forced.

---

## 2. Middleware & Throttling (`noon/middlewares.py`, `noon/settings.py`)

`CurlCffiDownloaderMiddleware` uses `curl_cffi.requests.AsyncSession(impersonate="chrome")`:
- **Proxy Rotation**: Reads template from `MERCORA_PROXY_AE` (via `PROXY_ENV_VAR`) with `{session_id}` substitution. Rotates session every `PROXY_ROTATE_EVERY` (`50`) requests, on `request.meta["rotate_session"]`, on `{403, 429, 503}`, or on transport errors.
- **Compression & Headers**: `HttpCompressionMiddleware` is disabled (`None`); middleware ensures `Accept-Encoding: gzip, deflate, br` and strips `content-encoding`, `content-length`, and `transfer-encoding` response headers.
- **Concurrency & Retries**: `CONCURRENT_REQUESTS = 4`, `CONCURRENT_REQUESTS_PER_DOMAIN = 4`, `DOWNLOAD_DELAY = 0.5`, `RANDOMIZE_DOWNLOAD_DELAY = True`, `DOWNLOAD_TIMEOUT = 15`, `AUTOTHROTTLE_ENABLED = True` (`START=0.5`, `MAX=15.0`, `TARGET=2.0`), `RETRY_TIMES = 3` (`RETRY_HTTP_CODES = [403, 429, 500, 502, 503, 504]`).

---

## 3. CLI Arguments

### `category_urls`

| Argument | Example | Description |
| :--- | :--- | :--- |
| `countries` | `ae` | Comma-separated country codes |
| `categories` | `electronics,small_appliances` | Comma-separated category IDs from `CATEGORIES` |
| `max_pages` | `15` | Override `MAX_PAGES_PER_CATEGORY` |
| `subcategories` | `true` / `false` | Override `CRAWL_SUBCATEGORIES` |
| `save_to_redis` | `true` / `false` | Override `SAVE_TO_REDIS` |

### `products`

| Argument | Example | Description |
| :--- | :--- | :--- |
| `countries` | `ae` | Comma-separated country codes |
| `sku` / `skus` | `N70105592V` | Direct SKU(s) to scrape |
| `url` | `https://www.noon.com/...` | Direct PDP URL |
| `input_file` | `data/discovered.jsonl` | Local JSONL target file |
| `from_redis` | `true` / `false` | Force Redis queue consumer mode |
| `recover` | `true` / `false` | Re-queue uncrawled discovered SKUs via `SDIFF` |
| `limit` | `100` | Max items to schedule |
| `idle_timeout` | `30` | Override `QUEUE_IDLE_TIMEOUT` |
| `save_to_redis` | `true` / `false` | Override `SAVE_TO_REDIS` |
| `push_to_backend_queue` | `true` / `false` | Override `PUSH_TO_BACKEND_QUEUE` |
| `daemon` | `true` / `false` | Enable/disable Always-On Daemon mode (48h max runtime, 180s idle reset) |

---

## 4. Redis Keys & Sample Output

- `mercora:noon:start_url` (`List` — daemon control-plane trigger, e.g. `RPUSH mercora:noon:start_url '["ae","sa"]'`)
- `mercora:noon:ae:discovered_skus` (`Set`)
- `mercora:noon:ae:urls_to_crawl` (`List`)
- `mercora:noon:ae:crawled_skus` (`Set`)
- `mercora:scraped_listings_queue` (`List` — `ScrapedListingRecord` JSON)

```json
{
  "StoreId": "bf2c2d7e-d7bb-5817-a753-635524d44e67",
  "StoreSku": "N70105592V",
  "Url": "https://www.noon.com/uae-en/apple-iphone-16-pro-max-256gb-uae-version/N70105592V/p/",
  "RawTitle": "Apple iPhone 16 Pro Max 256GB Desert Titanium 5G UAE Version (TDRA)",
  "RawBrand": "Apple",
  "CurrentPrice": 4699.0,
  "OriginalPrice": 5099.0,
  "InStock": true,
  "SellerName": "noon",
  "IsPrimeOrExpress": true,
  "RawAttributesJson": "{\"category_path\":\"Electronics & Mobiles > Mobiles\",\"breadcrumbs\":[\"Electronics & Mobiles\",\"Mobiles\"],\"model_number\":\"MYWJ3AE/A\",\"mpn\":\"A3296\",\"gtin\":\"012345678905\",\"ean_or_upc\":\"012345678905\",\"model_name\":null,\"condition\":\"New\",\"discount_percent\":7.84,\"variant_dimensions\":{\"color\":\"Desert Titanium\",\"storage\":\"256 GB\",\"regional_spec\":\"UAE_TDRA\"},\"images\":[],\"feature_bullets\":[],\"family_id\":null,\"specs\":{\"Color\":\"Desert Titanium\",\"Internal Memory\":\"256 GB\"}}",
  "CrawledAt": "2026-12-15T20:00:00+00:00",
  "Currency": "AED"
}
```

---

## 5. Testing

```bash
uv sync
uv run pytest -v
uv run scrapy list
```

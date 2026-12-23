import os
from dotenv import load_dotenv
from noon.services.contracts import get_store_id

load_dotenv()

BOT_NAME = "noon"
STORE_NAME = "noon"

SPIDER_MODULES = ["noon.spiders"]
NEWSPIDER_MODULE = "noon.spiders"

ROBOTSTXT_OBEY = False

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

CURL_CFFI_IMPERSONATE = "chrome"
PROXY_ENV_VAR = "MERCORA_PROXY_AE"
PROXY_ROTATE_EVERY = 50
DOWNLOAD_TIMEOUT = 15

CONCURRENT_REQUESTS = 4
CONCURRENT_REQUESTS_PER_DOMAIN = 4
DOWNLOAD_DELAY = 0.5
RANDOMIZE_DOWNLOAD_DELAY = True

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 0.5
AUTOTHROTTLE_MAX_DELAY = 15.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 2.0

RETRY_ENABLED = True
RETRY_TIMES = 3
RETRY_HTTP_CODES = [403, 429, 500, 502, 503, 504]

DOWNLOADER_MIDDLEWARES = {
    "scrapy.downloadermiddlewares.httpcompression.HttpCompressionMiddleware": None,
    "noon.middlewares.CurlCffiDownloaderMiddleware": 543,
}

ITEM_PIPELINES = {
    "noon.pipelines.RedisIngestionPipeline": 400,
}

SAVE_TO_REDIS = True
PUSH_TO_BACKEND_QUEUE = True
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_KEY_PREFIX = "mercora"
BACKEND_QUEUE_KEY = "mercora:scraped_listings_queue"

DEFAULT_COUNTRIES = ["ae"]
MAX_PAGES_PER_CATEGORY = 100
ITEMS_PER_PAGE = 50
MAX_CONSECUTIVE_EMPTY_PAGES = 2
CRAWL_SUBCATEGORIES = True
QUEUE_IDLE_TIMEOUT = 0.0
DAEMON_MAX_RUNTIME_SECONDS = int(os.getenv("DAEMON_MAX_RUNTIME_SECONDS", "172800"))
DAEMON_POLL_INTERVAL_SECONDS = float(os.getenv("DAEMON_POLL_INTERVAL_SECONDS", "2.0"))
SEEN_RESET_IDLE_SECONDS = int(os.getenv("SEEN_RESET_IDLE_SECONDS", "180"))

COUNTRIES = {
    "ae": {
        "code": "ae",
        "name": "United Arab Emirates",
        "prefix": "uae-en",
        "locale": "en-ae",
        "currency": "AED",
        "store_id": get_store_id("noon", "ae"),
    },
}

CATEGORIES = {
    "electronics": {
        "id": "electronics",
        "name": "Electronics & Mobiles",
        "path": "electronics-and-mobiles",
        "query": "electronics",
    },
    "mda_clp": {
        "id": "mda_clp",
        "name": "Major Domestic Appliances (MDA)",
        "path": "home-and-kitchen/home-appliances-31235/large-appliances",
        "query": "large appliances",
    },
    "small_appliances": {
        "id": "small_appliances",
        "name": "Small Appliances",
        "path": "home-and-kitchen/home-appliances-31235/small-appliances",
        "query": "small appliances",
    },
}

LOG_LEVEL = "INFO"
FEED_EXPORT_ENCODING = "utf-8"

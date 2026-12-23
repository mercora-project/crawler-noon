import logging
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode
import scrapy
from scrapy import signals
from scrapy.exceptions import DontCloseSpider

from noon.items import DiscoveredUrlItem
from noon.parsers import parse_catalog_api_response, parse_subcategory_links
from noon.services.redis_service import RedisService

logger = logging.getLogger("CategoryUrlSpider")


def _parse_bool(val: Optional[str]) -> Optional[bool]:
    if val is None:
        return None
    return str(val).lower() in ("true", "1", "yes")


class CategoryUrlSpider(scrapy.Spider):
    name = "category_urls"
    allowed_domains = ["noon.com"]

    def __init__(
        self,
        countries: Optional[str] = None,
        categories: Optional[str] = None,
        max_pages: Optional[str] = None,
        subcategories: Optional[str] = None,
        save_to_redis: Optional[str] = None,
        daemon: Optional[str] = None,
        one_shot: Optional[str] = None,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self._countries_arg = countries
        self._categories_arg = categories
        self._max_pages_arg = int(max_pages) if max_pages is not None else None
        self._subcategories_arg = _parse_bool(subcategories)
        self.save_to_redis = _parse_bool(save_to_redis)
        self._daemon_arg = _parse_bool(daemon)
        self._one_shot_arg = bool(_parse_bool(one_shot)) if one_shot is not None else False
        self.has_initial_seed = bool(self._countries_arg or self._categories_arg)

        self.max_pages = 100
        self._default_max_pages = 100
        self.items_per_page = 50
        self.max_consecutive_empty_pages = 2
        self.crawl_subcategories = True
        self.daemon_mode = False
        self.daemon_max_runtime = 172800.0
        self.daemon_poll_interval = 2.0
        self.started_at = time.monotonic()
        self.active_job_countries: List[str] = []

        self.redis_host = "localhost"
        self.redis_port = 6379
        self.redis_db = 0
        self.redis_key_prefix = "mercora"
        self.redis_service: Optional[RedisService] = None

        self.countries_map: Dict[str, Dict[str, Any]] = {}
        self.categories_map: Dict[str, Dict[str, Any]] = {}
        self.target_countries: List[Dict[str, Any]] = []
        self.target_categories: List[Dict[str, Any]] = []
        self.discovered_keys = set()
        self.total_discovered = 0

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        spider._init_from_settings(crawler.settings)
        crawler.signals.connect(spider.spider_idle, signal=signals.spider_idle)
        return spider

    def _init_from_settings(self, settings) -> None:
        self._default_max_pages = settings.getint("MAX_PAGES_PER_CATEGORY", 100)
        self.max_pages = (
            self._max_pages_arg
            if self._max_pages_arg is not None
            else self._default_max_pages
        )
        self.items_per_page = settings.getint("ITEMS_PER_PAGE", 50)
        self.max_consecutive_empty_pages = settings.getint("MAX_CONSECUTIVE_EMPTY_PAGES", 2)
        self.crawl_subcategories = (
            self._subcategories_arg
            if self._subcategories_arg is not None
            else settings.getbool("CRAWL_SUBCATEGORIES", True)
        )
        self.daemon_max_runtime = settings.getfloat("DAEMON_MAX_RUNTIME_SECONDS", 172800.0)
        self.daemon_poll_interval = settings.getfloat("DAEMON_POLL_INTERVAL_SECONDS", 2.0)

        self.redis_host = settings.get("REDIS_HOST", "localhost")
        self.redis_port = settings.getint("REDIS_PORT", 6379)
        self.redis_db = settings.getint("REDIS_DB", 0)
        prefix = settings.get("REDIS_KEY_PREFIX", "mercora")
        self.redis_key_prefix = prefix.split(":")[0] if ":" in prefix else prefix

        self.countries_map = settings.getdict("COUNTRIES")
        self.categories_map = settings.getdict("CATEGORIES")

        default_codes = settings.getlist("DEFAULT_COUNTRIES") or list(self.countries_map.keys())
        selected_codes = (
            [c.strip() for c in self._countries_arg.split(",") if c.strip()]
            if self._countries_arg
            else default_codes
        )
        self.target_countries = [
            self.countries_map[code] for code in selected_codes if code in self.countries_map
        ]

        if self._categories_arg:
            selected_cats = [c.strip() for c in self._categories_arg.split(",") if c.strip()]
            self.target_categories = [
                self.categories_map[cid] for cid in selected_cats if cid in self.categories_map
            ]
        else:
            self.target_categories = list(self.categories_map.values())

        if self.save_to_redis is not False:
            svc = RedisService(
                host=self.redis_host,
                port=self.redis_port,
                db=self.redis_db,
                key_prefix=self.redis_key_prefix,
            )
            if svc.is_connected():
                self.redis_service = svc

        if self._one_shot_arg:
            self.daemon_mode = False
        elif self._daemon_arg is not None:
            self.daemon_mode = bool(self._daemon_arg)
        elif self.save_to_redis is False:
            self.daemon_mode = False
        else:
            self.daemon_mode = self.redis_service is not None

    def _make_search_request(
        self,
        country: Dict[str, Any],
        category: Dict[str, Any],
        search_query: str,
        page: int,
        consecutive_zero_new: int = 0,
    ) -> scrapy.Request:
        qs = urlencode({"q": search_query, "limit": self.items_per_page, "page": page})
        api_url = f"https://www.noon.com/_svc/catalog/api/v3/u/search?{qs}"
        headers = {
            "X-Platform": "web",
            "X-Locale": country["locale"],
            "Accept": "application/json",
        }

        return scrapy.Request(
            url=api_url,
            headers=headers,
            callback=self.parse_catalog_page,
            dont_filter=True,
            meta={
                "country": country,
                "category": category,
                "search_query": search_query,
                "page": page,
                "consecutive_zero_new": consecutive_zero_new,
            },
        )

    def _resolve_job(
        self, job: Dict[str, Any]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[int]]:
        raw_countries = job.get("countries") or ([job["country"]] if job.get("country") else None)
        if raw_countries:
            expanded: List[str] = []
            for raw in raw_countries:
                code = str(raw).strip().lower()
                if code == "all":
                    for k in self.countries_map:
                        if k not in expanded:
                            expanded.append(k)
                elif code in self.countries_map and code not in expanded:
                    expanded.append(code)
            countries = [self.countries_map[c] for c in expanded]
        else:
            countries = list(self.target_countries)

        raw_cats = job.get("categories")
        if raw_cats:
            categories = [self.categories_map[cid] for cid in raw_cats if cid in self.categories_map]
        else:
            categories = list(self.target_categories)

        job_max_pages = int(job["max_pages"]) if job.get("max_pages") is not None else None
        return countries, categories, job_max_pages

    def _build_job_requests(
        self,
        countries: List[Dict[str, Any]],
        categories: List[Dict[str, Any]],
    ) -> List[scrapy.Request]:
        requests: List[scrapy.Request] = []
        for country in countries:
            c_prefix = country["prefix"]

            for cat in categories:
                cat_path = cat.get("path")
                search_query = cat.get("query", cat["id"])

                if self.crawl_subcategories and cat_path:
                    clean_root = cat_path.strip("/")
                    subcat_url = f"https://www.noon.com/{c_prefix}/{clean_root}/"
                    requests.append(
                        scrapy.Request(
                            url=subcat_url,
                            headers={"Accept": "text/html,application/xhtml+xml"},
                            callback=self.parse_subcategories,
                            dont_filter=True,
                            meta={
                                "country": country,
                                "category": cat,
                                "cat_path": cat_path,
                                "search_query": search_query,
                            },
                        )
                    )
                else:
                    requests.append(self._make_search_request(country, cat, search_query, page=1))
        return requests

    async def start(self):
        start_key = self.redis_service.get_start_url_key("noon") if self.redis_service else "mercora:noon:start_url"
        self.logger.info(
            "CategoryUrlSpider started | countries=%s | daemon=%s | Polling start_url key(s): [%s]",
            [c["code"] for c in self.target_countries],
            self.daemon_mode,
            start_key,
        )

        if self.has_initial_seed or not self.daemon_mode:
            if self.daemon_mode:
                self.active_job_countries = [c["code"] for c in self.target_countries]
            for req in self._build_job_requests(self.target_countries, self.target_categories):
                yield req
            return

        job = self.redis_service.pop_start_job("noon") if self.redis_service else None
        if job:
            countries, categories, job_max_pages = self._resolve_job(job)
            if countries and categories:
                if job_max_pages is not None:
                    self.max_pages = job_max_pages
                self.active_job_countries = [c["code"] for c in countries]
                self.logger.info(
                    "Daemon picked up start job | Countries: %s | Categories: %s",
                    self.active_job_countries,
                    [c["id"] for c in categories],
                )
                for req in self._build_job_requests(countries, categories):
                    yield req
                return

        self.logger.info("Daemon waiting on %s...", start_key)

    def spider_idle(self, spider=None):
        if not self.daemon_mode:
            return

        if self.active_job_countries:
            self.logger.info(
                "Daemon job finished | Countries: %s | Total discovered: %d",
                self.active_job_countries,
                self.total_discovered,
            )
            self.discovered_keys.clear()
            self.total_discovered = 0
            self.max_pages = self._max_pages_arg if self._max_pages_arg is not None else self._default_max_pages
            if self.redis_service:
                for c_code in self.active_job_countries:
                    self.redis_service.reset_discovered_set("noon", c_code)
            self.active_job_countries = []

        if (time.monotonic() - self.started_at) >= self.daemon_max_runtime:
            self.logger.info("Daemon max runtime (48h) reached. Exiting cleanly.")
            return

        job = self.redis_service.pop_start_job("noon") if self.redis_service else None
        if job:
            countries, categories, job_max_pages = self._resolve_job(job)
            if countries and categories:
                if job_max_pages is not None:
                    self.max_pages = job_max_pages
                self.active_job_countries = [c["code"] for c in countries]
                self.logger.info(
                    "Daemon starting job | Countries: %s | Categories: %s",
                    self.active_job_countries,
                    [c["id"] for c in categories],
                )
                for req in self._build_job_requests(countries, categories):
                    self.crawler.engine.crawl(req)
                raise DontCloseSpider

        if self.daemon_poll_interval > 0:
            time.sleep(self.daemon_poll_interval)
        raise DontCloseSpider

    def parse_subcategories(self, response):
        country = response.meta["country"]
        cat = response.meta["category"]
        cat_path = response.meta["cat_path"]
        search_query = response.meta["search_query"]

        targets = [(cat["id"], cat["name"], search_query)]
        leaves = parse_subcategory_links(response.text, country=country, category_path=cat_path, only_leaves=True)
        if leaves:
            self.logger.info("[%s] Found %d leaf subcategories for '%s'.", country["code"].upper(), len(leaves), cat_path)
            for leaf_path in leaves:
                leaf_slug = leaf_path.split("/")[-1]
                targets.append((
                    f"{cat['id']}:{leaf_slug}",
                    f"{cat['name']} > {leaf_slug.replace('-', ' ').title()}",
                    leaf_slug.replace("-", " "),
                ))

        for target_id, target_name, target_query in targets:
            target_cat = {"id": target_id, "name": target_name}
            yield self._make_search_request(country, target_cat, target_query, page=1)

    def parse_catalog_page(self, response):
        country = response.meta["country"]
        category = response.meta["category"]
        search_query = response.meta["search_query"]
        page = response.meta["page"]
        consecutive_zero_new = response.meta["consecutive_zero_new"]
        c_code = country["code"]

        try:
            data = response.json()
        except Exception as exc:
            self.logger.warning("[%s] [%s] Page %d returned invalid JSON: %s", c_code.upper(), category["id"], page, exc)
            return

        raw_items = parse_catalog_api_response(data, country=country, category=category)
        new_items_count = 0

        for raw in raw_items:
            dedup_key = f"{c_code}:{raw['sku']}"
            if dedup_key not in self.discovered_keys:
                self.discovered_keys.add(dedup_key)
                new_items_count += 1
                self.total_discovered += 1
                yield DiscoveredUrlItem(
                    sku=raw["sku"],
                    url=raw["url"],
                    title=raw.get("title"),
                    brand=raw.get("brand"),
                    price=raw.get("price"),
                    sale_price=raw.get("sale_price"),
                    is_buyable=raw.get("is_buyable", True),
                    category_id=raw["category_id"],
                    category_name=raw["category_name"],
                    country_code=raw["country_code"],
                    country_prefix=raw["country_prefix"],
                    currency=raw["currency"],
                    store_id=raw.get("store_id"),
                    discovered_at_utc=raw["discovered_at_utc"],
                )

        self.logger.info(
            "[%s] [%s] Page %d/%d -> %d items (%d new, total: %d)",
            c_code.upper(),
            category["id"],
            page,
            self.max_pages,
            len(raw_items),
            new_items_count,
            self.total_discovered,
        )

        if not raw_items or page >= self.max_pages:
            return

        if new_items_count == 0:
            consecutive_zero_new += 1
            if consecutive_zero_new >= self.max_consecutive_empty_pages:
                self.logger.info(
                    "[%s] [%s] Stopping after %d consecutive pages with 0 new items.",
                    c_code.upper(),
                    category["id"],
                    consecutive_zero_new,
                )
                return
        else:
            consecutive_zero_new = 0

        yield self._make_search_request(
            country,
            category,
            search_query,
            page=page + 1,
            consecutive_zero_new=consecutive_zero_new,
        )

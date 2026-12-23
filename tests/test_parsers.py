import json
from noon.parsers import (
    parse_catalog_api_response,
    parse_product_api_response,
    parse_product_html_fallback,
    parse_subcategory_links,
)
from noon.services.contracts import ProductDetail, ScrapedListingRecord, get_store_id

AE_COUNTRY = {
    "code": "ae",
    "name": "United Arab Emirates",
    "prefix": "uae-en",
    "locale": "en-ae",
    "currency": "AED",
    "store_id": get_store_id("noon", "ae"),
}


def test_parse_product_api_response_with_regional_spec_gtin_and_contract():
    api_payload = {
        "canonical_url": "/apple-iphone-16-pro-max-256gb-uae-version/N70105592V/p",
        "product": {
            "product_title": "Apple iPhone 16 Pro Max 256GB Desert Titanium 5G UAE Version (TDRA)",
            "brand": "apple",
            "gtin": "012345678905",
            "breadcrumbs": [
                {"name": "Home"},
                {"name": "Electronics & Mobiles"},
                {"name": "Mobiles"},
            ],
            "specifications": [
                {"name": "Color", "value": "Desert Titanium"},
                {"name": "Internal Memory", "value": "256gb"},
                {"name": "Model Number", "value": "MYWJ3AE/A, A3296"},
                {"name": "Version", "value": "UAE Version (TDRA)"},
            ],
            "variants": [
                {
                    "offers": [
                        {
                            "price": 5099,
                            "sale_price": 4699,
                            "store_name": "noon",
                            "flags": ["fbn", "express"],
                            "is_buyable": True,
                            "stock": 12,
                        }
                    ]
                }
            ],
            "product_rating": {"value": 4.8, "count": 210},
        },
    }

    parsed = parse_product_api_response(api_payload, country=AE_COUNTRY, sku="N70105592V")
    assert parsed is not None
    assert parsed["title"] == "Apple iPhone 16 Pro Max 256GB Desert Titanium 5G UAE Version (TDRA)"
    assert parsed["brand"] == "Apple"
    assert parsed["current_price"] == 4699.0
    assert parsed["original_price"] == 5099.0
    assert parsed["in_stock"] is True
    assert parsed["express_delivery"] is True

    raw_attrs = json.loads(parsed["raw_attributes_json"])
    assert raw_attrs["gtin"] == "012345678905"
    assert raw_attrs["ean_or_upc"] == "012345678905"
    assert raw_attrs["variant_dimensions"]["regional_spec"] == "UAE_TDRA"
    assert raw_attrs["variant_dimensions"]["storage"] == "256 GB"
    assert raw_attrs["mpn"] == "A3296"

    detail = ProductDetail(
        sku=parsed["sku"],
        url=parsed["url"],
        title=parsed["title"],
        brand=parsed["brand"],
        model_number=parsed["model_number"],
        mpn=parsed["mpn"],
        current_price=parsed["current_price"],
        original_price=parsed["original_price"],
        currency=parsed["currency"],
        country_code=parsed["country_code"],
        in_stock=parsed["in_stock"],
        seller_name=parsed["seller_name"],
        express_delivery=parsed["express_delivery"],
        store_id=parsed["store_id"],
        raw_attributes_json=parsed["raw_attributes_json"],
        scraped_at_utc=parsed["scraped_at_utc"],
    )
    record = ScrapedListingRecord.from_product_detail(detail).to_backend_dict()
    assert list(record.keys()) == [
        "StoreId",
        "StoreSku",
        "Url",
        "RawTitle",
        "RawBrand",
        "CurrentPrice",
        "OriginalPrice",
        "InStock",
        "SellerName",
        "IsPrimeOrExpress",
        "RawAttributesJson",
        "CrawledAt",
        "Currency",
    ]
    assert record["StoreId"] == "bf2c2d7e-d7bb-5817-a753-635524d44e67"
    assert record["Currency"] == "AED"


def test_noon_get_store_id_deterministic_and_env_override(monkeypatch):
    monkeypatch.delenv("MERCORA_STORE_ID_NOON_AE", raising=False)
    assert get_store_id("noon", "ae") == "bf2c2d7e-d7bb-5817-a753-635524d44e67"

    monkeypatch.setenv("MERCORA_STORE_ID_NOON_AE", "custom-noon-uuid")
    assert get_store_id("noon", "ae") == "custom-noon-uuid"


def test_parse_product_api_response_rejects_empty_product():
    assert parse_product_api_response({}, AE_COUNTRY, "N123") is None
    assert parse_product_api_response({"product": {"product_title": ""}}, AE_COUNTRY, "N123") is None


def test_parse_product_html_fallback_rejects_blocked_or_empty_html():
    assert parse_product_html_fallback("", AE_COUNTRY, "N123", "https://www.noon.com/uae-en/p/N123/") is None
    blocked_html = "<html><head><title>Access Denied</title></head><body>Cloudflare / Akamai block</body></html>"
    assert parse_product_html_fallback(blocked_html, AE_COUNTRY, "N123", "https://www.noon.com/uae-en/p/N123/") is None

    empty_title_ld = """
    <html><head>
    <script type="application/ld+json">{"@type": "Product", "name": "", "offers": {"price": 100}}</script>
    </head></html>
    """
    assert parse_product_html_fallback(empty_title_ld, AE_COUNTRY, "N123", "https://www.noon.com/uae-en/p/N123/") is None


def test_parse_product_html_fallback_valid_ld_json():
    html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@type": "Product",
      "name": "Sony WH-1000XM5 Wireless Headphones",
      "brand": {"name": "sony"},
      "gtin13": "012345678905",
      "offers": {
        "price": 1199,
        "availability": "https://schema.org/InStock",
        "seller": {"name": "noon"}
      }
    }
    </script>
    </head></html>
    """
    parsed = parse_product_html_fallback(html, AE_COUNTRY, "N533", "https://www.noon.com/uae-en/p/N533/")
    assert parsed is not None
    assert parsed["title"] == "Sony WH-1000XM5 Wireless Headphones"
    assert parsed["brand"] == "Sony"
    assert parsed["current_price"] == 1199.0
    assert parsed["in_stock"] is True


def test_parse_catalog_api_response_and_subcategories():
    cat = {"id": "electronics", "name": "Electronics"}
    items = parse_catalog_api_response(
        {"hits": [{"sku": "N111", "name": "Phone", "url": "phone", "price": 999}]},
        country=AE_COUNTRY,
        category=cat,
    )
    assert len(items) == 1
    assert items[0]["url"] == "https://www.noon.com/uae-en/phone/N111/p/"

    html = '<a href="/uae-en/electronics-and-mobiles/mobiles/">Mobiles</a><a href="/uae-en/electronics-and-mobiles/mobiles/smartphones/">Smartphones</a>'
    leaves = parse_subcategory_links(html, AE_COUNTRY, "electronics-and-mobiles", only_leaves=True)
    assert leaves == ["electronics-and-mobiles/mobiles/smartphones"]


def test_spiders_initialize_from_project_settings(monkeypatch):
    monkeypatch.setenv("SCRAPY_SETTINGS_MODULE", "noon.settings")
    from scrapy.crawler import Crawler
    from scrapy.utils.project import get_project_settings
    from noon.spiders.category_url_spider import CategoryUrlSpider
    from noon.spiders.product_detail_spider import ProductDetailSpider

    settings = get_project_settings()

    cat_crawler = Crawler(CategoryUrlSpider, settings)
    cat_spider = CategoryUrlSpider.from_crawler(
        cat_crawler,
        countries="ae",
        categories="small_appliances",
        max_pages="15",
        subcategories="false",
    )
    assert [c["code"] for c in cat_spider.target_countries] == ["ae"]
    assert [c["id"] for c in cat_spider.target_categories] == ["small_appliances"]
    assert cat_spider.max_pages == 15
    assert cat_spider.crawl_subcategories is False

    prod_crawler = Crawler(ProductDetailSpider, settings)
    prod_spider = ProductDetailSpider.from_crawler(
        prod_crawler,
        countries="ae",
        sku="N70105592V",
        from_redis="false",
    )
    assert list(prod_spider.target_countries.keys()) == ["ae"]
    assert prod_spider.sku_list == ["N70105592V"]
    assert prod_spider.idle_timeout == 0.0

    import pytest
    from scrapy.exceptions import DontCloseSpider
    prod_spider.streaming_redis = True
    prod_spider.daemon_mode = True
    prod_spider.daemon_poll_interval = 0.0
    prod_spider._pop_redis_batch = lambda: []
    with pytest.raises(DontCloseSpider):
        prod_spider.spider_idle(prod_spider)


def test_noon_discount_percent_in_api_and_html_envelopes():
    import json
    from noon.parsers import parse_product_api_response, parse_product_html_fallback

    api_payload = {
        "product": {
            "product_title": "Test Watch",
            "variants": [{"offers": [{"price": 1000, "sale_price": 750, "is_buyable": True, "stock": 5}]}],
        }
    }
    api_parsed = parse_product_api_response(api_payload, AE_COUNTRY, "N999")
    assert json.loads(api_parsed["raw_attributes_json"])["discount_percent"] == 25.0

    html = """
    <html><head>
    <script type="application/ld+json">
    {"@type":"Product","name":"Test Watch","offers":{"price":500,"availability":"https://schema.org/InStock"}}
    </script>
    </head></html>
    """
    html_parsed = parse_product_html_fallback(html, AE_COUNTRY, "N999", "https://www.noon.com/uae-en/p/N999/")
    assert json.loads(html_parsed["raw_attributes_json"])["discount_percent"] == 0.0


def test_redis_pipeline_from_crawler_no_deprecation(monkeypatch, recwarn):
    monkeypatch.setenv("SCRAPY_SETTINGS_MODULE", "noon.settings")
    from unittest.mock import MagicMock
    from scrapy.crawler import Crawler
    from scrapy.utils.project import get_project_settings
    from noon.items import ProductDetailItem
    from noon.pipelines import RedisIngestionPipeline
    from noon.spiders.product_detail_spider import ProductDetailSpider

    settings = get_project_settings()
    crawler = Crawler(ProductDetailSpider, settings)
    crawler.spider = ProductDetailSpider.from_crawler(crawler, sku="N70105592V", save_to_redis="false")

    pipeline = RedisIngestionPipeline.from_crawler(crawler)
    pipeline.open_spider()
    assert pipeline.save_to_redis is False

    mock_svc = MagicMock()
    pipeline.redis_service = mock_svc
    pipeline.push_to_backend_queue = True

    item = ProductDetailItem(
        sku="N70105592V",
        url="https://www.noon.com/uae-en/p/N70105592V/",
        title="iPhone 16 Pro",
        current_price=4699.0,
        original_price=5099.0,
        currency="AED",
        country_code="ae",
        in_stock=True,
        specifications={"Storage": "256 GB"},
        store_id="22222222-2222-2222-2222-222222222222",
    )
    pipeline.process_item(item)
    mock_svc.mark_crawled.assert_called_once_with("noon", "ae", "N70105592V")
    mock_svc.push_to_ingestion_queue.assert_called_once()
    assert not [w for w in recwarn if "ScrapyDeprecationWarning" in w.category.__name__]


def test_noon_redis_pop_start_job_formats():
    from unittest.mock import MagicMock
    from noon.services.redis_service import RedisService

    svc = RedisService(host="127.0.0.1", port=6399, key_prefix="mercora")
    mock_client = MagicMock()
    svc.client = mock_client

    assert svc.get_start_url_key("noon") == "mercora:noon:start_url"
    mock_client.lpop.side_effect = [
        '["ae", "sa"]',
        '{"countries": ["ae"], "categories": ["small_appliances"], "max_pages": 4}',
        "ae,sa",
        None,
    ]
    assert svc.pop_start_job("noon") == {"countries": ["ae", "sa"]}
    assert svc.pop_start_job("noon") == {
        "countries": ["ae"],
        "categories": ["small_appliances"],
        "max_pages": 4,
    }
    assert svc.pop_start_job("noon") == {"countries": ["ae", "sa"]}
    assert svc.pop_start_job("noon") is None


def test_noon_category_spider_daemon_reset_and_max_runtime(monkeypatch):
    import pytest
    import time
    from unittest.mock import MagicMock
    from scrapy.crawler import Crawler
    from scrapy.exceptions import DontCloseSpider
    from scrapy.utils.project import get_project_settings
    from noon.spiders.category_url_spider import CategoryUrlSpider

    monkeypatch.setenv("SCRAPY_SETTINGS_MODULE", "noon.settings")
    settings = get_project_settings()
    crawler = Crawler(CategoryUrlSpider, settings)
    spider = CategoryUrlSpider.from_crawler(crawler, daemon="true", save_to_redis="false")
    spider.daemon_poll_interval = 0.0
    assert spider.daemon_mode is True

    mock_svc = MagicMock()
    spider.redis_service = mock_svc
    crawler.engine = MagicMock()

    spider.active_job_countries = ["ae"]
    spider.discovered_keys.add("ae:N123")
    spider.total_discovered = 17
    mock_svc.pop_start_job.return_value = {"countries": ["ae"], "categories": ["small_appliances"], "max_pages": 2}

    with pytest.raises(DontCloseSpider):
        spider.spider_idle(spider)

    mock_svc.reset_discovered_set.assert_called_once_with("noon", "ae")
    assert spider.total_discovered == 0
    assert spider.discovered_keys == set()
    assert spider.active_job_countries == ["ae"]
    assert spider.max_pages == 2
    assert crawler.engine.crawl.call_count >= 1

    spider.active_job_countries = []
    mock_svc.pop_start_job.return_value = None
    spider.started_at = time.monotonic() - spider.daemon_max_runtime - 1.0
    spider.spider_idle(spider)


def test_noon_product_spider_daemon_skips_crawled_resets_after_180s_and_exits_at_48h(monkeypatch):
    import pytest
    import time
    from unittest.mock import MagicMock
    from scrapy.crawler import Crawler
    from scrapy.exceptions import DontCloseSpider
    from scrapy.utils.project import get_project_settings
    from noon.spiders.product_detail_spider import ProductDetailSpider

    monkeypatch.setenv("SCRAPY_SETTINGS_MODULE", "noon.settings")
    settings = get_project_settings()
    crawler = Crawler(ProductDetailSpider, settings)
    spider = ProductDetailSpider.from_crawler(crawler, countries="ae", daemon="true")
    spider.daemon_poll_interval = 0.0
    spider.streaming_redis = True
    crawler.engine = MagicMock()

    mock_svc = MagicMock()
    spider.redis_service = mock_svc
    mock_svc.pop_crawl_targets.side_effect = [
        [
            {"sku": "N_CRAWLED", "country_code": "ae"},
            {"sku": "N_FRESH", "country_code": "ae"},
        ],
        [],
        [],
        [],
        [],
    ]
    mock_svc.is_crawled.side_effect = lambda store, c, sku: sku == "N_CRAWLED"

    batch = spider._pop_redis_batch()
    assert [t["sku"] for t in batch] == ["N_FRESH"]

    spider.idle_since = time.monotonic() - 181.0
    with pytest.raises(DontCloseSpider):
        spider.spider_idle(spider)

    mock_svc.reset_crawled_set.assert_called_once_with("noon", "ae")
    assert spider.seen_skus == set()
    assert spider.seen_reset_done is True

    with pytest.raises(DontCloseSpider):
        spider.spider_idle(spider)
    assert mock_svc.reset_crawled_set.call_count == 1

    spider.started_at = time.monotonic() - spider.daemon_max_runtime - 1.0
    spider.spider_idle(spider)


def test_noon_audit_fixes_variant_match_null_stock_brand_mpn_and_url_sku(monkeypatch):
    import json
    from scrapy.crawler import Crawler
    from scrapy.utils.project import get_project_settings
    from noon.parsers import parse_product_api_response
    from noon.spiders.product_detail_spider import ProductDetailSpider

    payload = {
        "product": {
            "product_title": "Widget Pro SM-X999",
            "brand": "Generic",
            "specifications": [{"name": "Model Number", "value": "SM-X999"}],
            "variants": [
                {"sku": "N_OTHER", "offers": [{"price": 100, "sale_price": 90, "is_buyable": True, "stock": 5}]},
                {"sku": "N_TARGET", "offers": [{"price": 250, "sale_price": 200, "is_buyable": True, "stock": None}]},
            ],
        }
    }
    parsed = parse_product_api_response(payload, AE_COUNTRY, "N_TARGET")
    assert parsed is not None
    assert parsed["brand"] is None
    assert parsed["current_price"] == 200.0
    assert parsed["original_price"] == 250.0
    assert parsed["in_stock"] is True
    assert parsed["mpn"] == parsed["model_number"] == "SM-X999"
    assert json.loads(parsed["raw_attributes_json"])["mpn"] == "SM-X999"

    monkeypatch.setenv("SCRAPY_SETTINGS_MODULE", "noon.settings")
    settings = get_project_settings()
    assert settings.get("STORE_NAME") == "noon"
    crawler = Crawler(ProductDetailSpider, settings)
    spider = ProductDetailSpider.from_crawler(crawler, countries="ae", save_to_redis="false")
    req = spider._make_api_request({"url": "https://www.noon.com/uae-en/widget/N12345678A/p/", "country_code": "ae"})
    assert req is not None
    assert req.url.endswith("/product/N12345678A")



import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from app import config, db, safeway, service
from app.timeutil import utcnow

TEST_STORE = {
    "store_id": "1234",
    "banner": "safeway",
    "name": "Safeway",
    "address": None,
    "city": None,
    "state": None,
    "url": "https://example.test/store",
    "label": "Safeway — Test Store",
}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        self.old_delay = config.REQUEST_DELAY_SECONDS
        self.old_resolve_store = safeway.resolve_store
        self.old_search_products = safeway.search_products

        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"
        config.REQUEST_DELAY_SECONDS = 0
        self.searches = []

        safeway.resolve_store = lambda force=False: dict(TEST_STORE)

        def fake_search(query, store_id, rows=None):
            self.searches.append((query, store_id))
            return {
                "numFound": 1,
                "docs": [
                    {
                        "name": f"Test {query.title()}",
                        "pid": query,
                        "upc": "000",
                        "inventoryAvailable": "1",
                        "aisleLocation": "Aisle 16",
                        "departmentName": "Test Department",
                        "aisleName": "Test Aisle|1_1",
                        "shelfName": "Test Shelf",
                        "price": 1.0,
                        "dispItemSizeQty": "16.0",
                        "dispUnitOfMeasure": "OZ",
                        "labels": [{"labelName": "16 oz"}],
                    }
                ],
            }

        safeway.search_products = fake_search

    def tearDown(self):
        config.DB_PATH = self.old_path
        config.REQUEST_DELAY_SECONDS = self.old_delay
        safeway.resolve_store = self.old_resolve_store
        safeway.search_products = self.old_search_products
        self.temp_dir.cleanup()

    def test_lookup_caches_live_results(self):
        first = service.lookup_text("Milk, eggs")
        self.assertEqual([item["ingredient"] for item in first["items"]], ["eggs", "Milk"])
        self.assertEqual(first["summary"]["live_fetches"], 2)
        self.assertEqual(first["summary"]["cache_hits"], 0)
        self.assertEqual(len(self.searches), 2)

        second = service.lookup_text("milk, EGGS")
        self.assertEqual(second["summary"]["live_fetches"], 0)
        self.assertEqual(second["summary"]["cache_hits"], 2)
        self.assertEqual(len(self.searches), 2)

    def test_lookup_stores_sorted_alternatives(self):
        docs = [
            {
                "name": "Brand A Salami - 7 Oz",
                "pid": "a",
                "price": 7.0,
                "itemSizeQty": "7",
                "unitOfMeasure": "OZ",
                "inventoryAvailable": "1",
                "aisleLocation": "Deli",
                "departmentName": "Deli",
            },
            {
                "name": "Brand B Salami - 10 Oz",
                "pid": "b",
                "price": 8.0,
                "itemSizeQty": "10",
                "unitOfMeasure": "OZ",
                "inventoryAvailable": "1",
                "aisleLocation": "Deli",
                "departmentName": "Deli",
            },
            {
                "name": "Mystery Salami",
                "pid": "c",
                "price": 2.99,
                "inventoryAvailable": "0",
                "aisleLocation": "Deli",
                "departmentName": "Deli",
            },
        ]
        safeway.search_products = lambda query, store_id, rows=None: {"docs": docs}

        data = service.lookup_text("salami")
        item = data["items"][0]
        self.assertEqual(
            [option["product_name"] for option in item["alternatives"]],
            ["Brand B Salami - 10 Oz", "Brand A Salami - 7 Oz", "Mystery Salami"],
        )
        self.assertAlmostEqual(item["alternatives"][0]["price_per_unit"], 0.8)

        # The comparison list is cached with the ingredient row.
        cached = service.lookup_text("salami")
        self.assertEqual(cached["summary"]["cache_hits"], 1)
        self.assertEqual(
            [option["product_name"] for option in cached["items"][0]["alternatives"]],
            ["Brand B Salami - 10 Oz", "Brand A Salami - 7 Oz", "Mystery Salami"],
        )

    def test_lookup_marks_stale_cache_rows(self):
        service.lookup_text("Milk")
        key = service.cache_key("1234", "Milk")
        row = db.get_many([key])[key]
        row["cached_at"] = utcnow() - timedelta(days=40)
        db.upsert(row)

        data = service.lookup_text("Milk")
        self.assertEqual(data["summary"]["cache_hits"], 1)
        self.assertEqual(data["summary"]["stale"], 1)
        self.assertTrue(data["items"][0]["stale"])
        self.assertEqual(len(self.searches), 1)

    def test_refresh_stale_updates_timestamp(self):
        service.lookup_text("Milk")
        key = service.cache_key("1234", "Milk")
        row = db.get_many([key])[key]
        row["cached_at"] = utcnow() - timedelta(days=40)
        db.upsert(row)

        result = service.refresh_stale()
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["refreshed"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(len(self.searches), 2)

        refreshed_row = db.get_many([key])[key]
        self.assertGreater(refreshed_row["cached_at"], utcnow() - timedelta(hours=1))

    def test_refresh_keeps_old_row_on_network_error(self):
        service.lookup_text("Milk")
        key = service.cache_key("1234", "Milk")
        row = db.get_many([key])[key]
        row["cached_at"] = utcnow() - timedelta(days=40)
        db.upsert(row)

        def failing_search(query, store_id, rows=None):
            raise safeway.SafewayError("network down")

        safeway.search_products = failing_search
        result = service.refresh_stale()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["refreshed"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(len(db.get_many([key])), 1)
        self.assertEqual(db.stats("1234", 30)["stale"], 1)

    def test_empty_text_returns_empty_result(self):
        data = service.lookup_text("   \n ")
        self.assertEqual(data["items"], [])
        self.assertEqual(data["summary"]["total"], 0)

    def test_cached_row_without_structured_size_gets_unit_price(self):
        service.lookup_text("Milk")
        key = service.cache_key("1234", "Milk")
        row = db.get_many([key])[key]

        # Simulate a row written by the pre-unit-price version.
        row["size"] = "16 oz"
        row["size_quantity"] = None
        row["size_unit"] = None
        row["price_per_unit"] = None
        row["price_per_unit_label"] = None
        row["price"] = 1.0
        db.upsert(row)

        data = service.lookup_text("Milk")
        item = data["items"][0]
        self.assertEqual(data["summary"]["cache_hits"], 1)
        self.assertAlmostEqual(item["price_per_unit"], 1.0 / 16)
        self.assertEqual(item["price_per_unit_display"], "$0.062/oz")


if __name__ == "__main__":
    unittest.main()

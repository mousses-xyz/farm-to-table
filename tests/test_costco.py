import tempfile
import unittest
from pathlib import Path

from app import config, costco, db, matching, service
from app.timeutil import utcnow

TEST_STORE = {
    "retailer": "costco",
    "store_id": "2891",
    "name": "Costco",
    "warehouse_name": "Test Warehouse",
    "address": "1 Test Way",
    "city": "Testville",
    "state": "AZ",
    "postal_code": "00000",
    "url": "https://www.costco.com/w/-/2891",
    "label": "Costco — Test Warehouse, AZ",
    "same_day": {"shop_id": "1", "warehouse_number": "2891"},
}


class MatchingTests(unittest.TestCase):
    def test_head_noun_skips_grade_and_size_segments(self):
        self.assertEqual(
            matching.head_noun("Kirkland Signature Eggs, Large, 24-count"),
            ["kirkland", "signature", "eggs"],
        )
        self.assertEqual(
            matching.head_noun("Horizon, Organic Whole Milk, 8 oz, 18 Count"),
            ["horizon", "organic", "whole", "milk"],
        )

    def test_single_word_query_requires_head_noun(self):
        self.assertIsNotNone(matching.score_name("Kirkland Signature Milk", ["milk"]))
        self.assertIsNone(matching.score_name("Milk Chocolate Bars", ["milk"]))
        self.assertIsNone(matching.score_name("Moon Cakes", ["eggs"]))

    def test_multi_word_query_rejects_missing_meaningful_term(self):
        self.assertIsNone(
            matching.score_name("Instant Udon Noodles", ["lasagna", "noodles"])
        )
        self.assertIsNotNone(
            matching.score_name(
                "Kirkland Signature Chicken Breast Nuggets",
                ["chicken", "breast"],
            )
        )

    def test_generic_modifiers_are_optional(self):
        self.assertIsNotNone(
            matching.score_name("Organic Dried Oregano", ["fresh", "oregano"])
        )

    def test_costco_synonyms(self):
        self.assertEqual(costco._search_phrase("toilet paper"), "bath tissue")
        self.assertEqual(costco._search_phrase("garbage bags"), "trash bags")
        self.assertEqual(
            matching.synonym_terms("toilet paper"), ["bath", "tissue"]
        )


class SizeAndDepartmentTests(unittest.TestCase):
    def test_multipack_size_is_multiplied(self):
        parsed, _, label = costco._size_fields(
            "Kirkland Signature Whole Milk, 1 Gallon, 2-count", "each"
        )
        self.assertEqual(label, "2 x 1 gal")
        self.assertAlmostEqual(parsed["quantity"], 256.0)

        parsed, _, label = costco._size_fields(
            "Kirkland Signature Eggs, Large, 24-count", "each"
        )
        self.assertEqual(label, "24 ct")
        self.assertEqual(parsed["unit"], "ct")

    def test_infer_department(self):
        self.assertEqual(
            costco.infer_department("Plain Milk", "Kirkland Milk"),
            "Dairy & Eggs",
        )
        self.assertEqual(
            costco.infer_department(None, "Bananas, 3 lbs"),
            "Produce",
        )
        self.assertEqual(
            costco.infer_department("Laundry Detergent Pods", "Tide"),
            "Paper & Cleaning",
        )


class OptionParsingTests(unittest.TestCase):
    def test_same_day_option_maps_price_stock_and_channel(self):
        item = {
            "id": "items_2891-1",
            "productId": "19208138",
            "name": "Kirkland Signature Whole Milk, 1 Gallon, 2-count",
            "size": "each",
            "availability": {"available": True, "stockLevel": "highlyInStock"},
            "price": {
                "viewSection": {
                    "priceValueString": "5.44",
                    "itemDetails": {"priceValueString": "5.44"},
                }
            },
            "viewSection": {
                "itemImage": {"url": "https://example.test/milk.jpg"},
                "trackingProperties": {"product_category_name": "Plain Milk"},
            },
            "productCanonicalUrl": {
                "canonicalUrl": "https://sameday.costco.com/store/costco/products/1"
            },
        }

        option = costco._same_day_option(item)

        self.assertEqual(option["price"], 5.44)
        self.assertTrue(option["in_store"])
        self.assertFalse(option["online_only"])
        self.assertEqual(option["channel"], "warehouse")
        self.assertEqual(option["department"], "Dairy & Eggs")
        self.assertEqual(option["image_url"], "https://example.test/milk.jpg")
        self.assertTrue(option["in_stock"])
        self.assertAlmostEqual(option["price_per_unit"], 5.44 / 256.0)

    def test_online_option_channel_flags(self):
        catalog_row = {
            "catalog_id": "4000435650",
            "name": "Little Spoon Yogurt",
            "product_url": "https://www.costco.com/p/-/4000435650",
        }
        product = {
            "itemNumber": "4000435650",
            "buyable": 1,
            "programTypes": "ShipIt,SiteControlledInventory,Standard",
            "priceData": {"price": "89.99", "listPrice": "-1"},
            "description": {
                "shortDescription": "Little Spoon Kid's YoGos, Yogurt Pouches"
            },
            "attributes": [{"key": "Brand", "value": "Little Spoon"}],
            "additionalFieldData": {},
        }

        option = costco._online_option(catalog_row, product)

        self.assertFalse(option["in_store"])
        self.assertTrue(option["online_only"])
        self.assertFalse(option["warehouse_only"])
        self.assertEqual(option["channel"], "online")
        self.assertEqual(option["price"], 89.99)
        self.assertEqual(option["product_url"], catalog_row["product_url"])

    def test_online_option_warehouse_only(self):
        catalog_row = {
            "catalog_id": "100688557",
            "name": "Kirkland Milk",
            "product_url": "https://www.costco.com/p/-/100688557",
        }
        product = {
            "itemNumber": "100688557",
            "buyable": 0,
            "programTypes": "InWarehouse,ShipIt,Standard",
            "priceData": {"price": "0.00000", "listPrice": "-1"},
            "description": {"shortDescription": "Kirkland Signature Milk"},
            "attributes": [],
            "additionalFieldData": {},
        }

        option = costco._online_option(catalog_row, product)

        self.assertTrue(option["in_store"])
        self.assertFalse(option["online_only"])
        self.assertTrue(option["warehouse_only"])
        self.assertEqual(option["channel"], "warehouse")

    def test_merge_prefers_same_day_and_records_online_channel(self):
        same_day = [
            {
                "product_name": "Kirkland Signature Whole Milk, 1 Gallon, 2-count",
                "price": 5.44,
                "in_store": True,
                "online_only": False,
                "warehouse_only": False,
                "channel": "warehouse",
                "source": "same_day",
                "image_url": "https://example.test/milk.jpg",
            }
        ]
        online = [
            {
                "product_name": "Kirkland Signature Whole Milk, 1 Gallon, 2-count",
                "price": 7.99,
                "in_store": True,
                "online_only": False,
                "warehouse_only": False,
                "channel": "both",
                "source": "online",
                "image_url": None,
            }
        ]

        merged = costco._merge_options(same_day, online)

        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["price"], 5.44)
        self.assertEqual(merged[0]["online_price"], 7.99)
        self.assertEqual(merged[0]["channel"], "both")
        self.assertEqual(merged[0]["image_url"], "https://example.test/milk.jpg")

    def test_choose_best_uses_matching_name(self):
        options = [
            {
                "product_name": "Paper Plates, 200-count",
                "in_store": True,
                "channel": "warehouse",
                "in_stock": True,
                "price": 10.0,
                "source": "same_day",
            },
            {
                "product_name": "Bounty Paper Towels, 12-count",
                "in_store": True,
                "channel": "warehouse",
                "in_stock": True,
                "price": 25.0,
                "source": "same_day",
            },
        ]
        chosen = costco._choose_best(options, "paper towels")
        self.assertEqual(chosen["product_name"], "Bounty Paper Towels, 12-count")


class SitemapTests(unittest.TestCase):
    def test_parse_product_sitemap(self):
        xml = """
        <urlset>
          <url><loc>https://www.costco.com/kirkland-whole-milk%2c-2-count.product.100688557.html</loc></url>
          <url><loc>https://www.costco.com/p/-/kirkland-eggs/4000240044</loc></url>
        </urlset>
        """
        rows = costco._parse_product_sitemap(xml)
        by_id = {row["catalog_id"]: row for row in rows}
        self.assertIn("100688557", by_id)
        self.assertIn("4000240044", by_id)
        self.assertEqual(
            by_id["100688557"]["product_url"],
            "https://www.costco.com/p/-/100688557",
        )


class CatalogDbTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"

    def tearDown(self):
        config.DB_PATH = self.old_path
        self.temp_dir.cleanup()

    def test_replace_and_stats(self):
        db.replace_costco_catalog(
            [
                {
                    "catalog_id": "1",
                    "slug": "test",
                    "name": "Test Product",
                    "product_url": "https://www.costco.com/p/-/1",
                    "lastmod": None,
                }
            ]
        )
        rows = db.costco_catalog()
        stats = db.costco_catalog_stats()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Test Product")
        self.assertEqual(stats["count"], 1)
        self.assertIsNotNone(stats["indexed_at"])


class StoreConfigTests(unittest.TestCase):
    def test_resolve_store_requires_zip(self):
        old_zip = config.COSTCO_ZIP
        old_id = config.COSTCO_WAREHOUSE_ID
        old_cache = costco._store_cache
        try:
            config.COSTCO_ZIP = ""
            config.COSTCO_WAREHOUSE_ID = None
            costco._store_cache = None
            with self.assertRaisesRegex(costco.CostcoError, "COSTCO_ZIP is not set"):
                costco.resolve_store()
        finally:
            config.COSTCO_ZIP = old_zip
            config.COSTCO_WAREHOUSE_ID = old_id
            costco._store_cache = old_cache


class ServiceRetailerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        self.old_resolve = costco.resolve_store
        self.old_lookup = costco.lookup
        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"

        costco.resolve_store = lambda force=False: dict(TEST_STORE)

        def fake_lookup(ingredient, store):
            now = utcnow()
            return costco.to_row(
                {
                    "product_name": f"Costco {ingredient}",
                    "pid": ingredient,
                    "department": "Dairy & Eggs",
                    "aisle": None,
                    "aisle_name": "Plain Milk",
                    "shelf_name": "Plain Milk",
                    "price": 4.0,
                    "size": "1 gal",
                    "size_quantity": 128.0,
                    "size_unit": "fl_oz",
                    "price_per_unit": 4.0 / 128,
                    "price_per_unit_label": "$/fl oz",
                    "in_stock": True,
                    "image_url": None,
                    "in_store": True,
                    "online_only": False,
                    "warehouse_only": False,
                    "channel": "warehouse",
                    "product_url": "https://sameday.costco.test/1",
                },
                ingredient,
                ingredient,
                store,
                now,
                alternatives=[],
            )

        costco.lookup = fake_lookup

    def tearDown(self):
        config.DB_PATH = self.old_path
        costco.resolve_store = self.old_resolve
        costco.lookup = self.old_lookup
        self.temp_dir.cleanup()

    def test_lookup_uses_costco_store_and_cache_key(self):
        data = service.lookup_text("Milk", "costco")
        self.assertEqual(data["retailer"], "costco")
        self.assertEqual(data["store"]["label"], TEST_STORE["label"])
        self.assertEqual(data["items"][0]["product_name"], "Costco Milk")
        self.assertTrue(data["items"][0]["in_store"])

        key = service.cache_key("2891", "Milk", "costco")
        row = db.get_many([key])[key]
        self.assertEqual(row["retailer"], "costco")
        self.assertTrue(row["in_store"])

    def test_unknown_retailer_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown retailer"):
            service.lookup_text("Milk", "target")


if __name__ == "__main__":
    unittest.main()

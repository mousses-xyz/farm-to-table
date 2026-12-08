import json
import unittest

from app import safeway
from app.timeutil import utcnow


class SafewayMatchTests(unittest.TestCase):
    def test_build_query_strips_quantities_and_filler(self):
        self.assertEqual(safeway.build_query("2 cups flour"), "flour")
        self.assertEqual(safeway.build_query("fresh oregano"), "fresh oregano")
        self.assertEqual(safeway.build_query("dried oregano"), "dried oregano")
        self.assertEqual(safeway.build_query("ground meat"), "ground meat")
        self.assertEqual(safeway.build_query("ground beef"), "ground beef")
        self.assertEqual(safeway.build_query("salt and pepper"), "salt pepper")
        self.assertEqual(safeway.build_query("Milk"), "milk")

    def test_choose_best_ignores_unrelated_results(self):
        docs = [
            {
                "name": "Paper Towels",
                "inventoryAvailable": "1",
                "aisleLocation": "Aisle 13",
            },
            {
                "name": "Lucerne Milk Whole 1 Gallon",
                "inventoryAvailable": "1",
                "aisleLocation": "Aisle 16",
            },
        ]
        chosen = safeway.choose_best(docs, "milk")
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["name"], "Lucerne Milk Whole 1 Gallon")

        self.assertIsNone(safeway.choose_best(docs, "asdfqwerzz"))

    def test_choose_best_handles_plural_variants(self):
        docs = [
            {
                "name": "Red Roma Tomato",
                "inventoryAvailable": "1",
                "aisleLocation": "Produce",
            }
        ]
        chosen = safeway.choose_best(docs, "tomatoes")
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["name"], "Red Roma Tomato")

    def test_in_stock_breaks_a_rank_tie(self):
        docs = [
            {
                "name": "Test Milk",
                "inventoryAvailable": "0",
                "aisleLocation": "Aisle 16",
            },
            {
                "name": "Test Milk",
                "inventoryAvailable": "1",
                "aisleLocation": "Aisle 16",
            },
        ]
        chosen = safeway.choose_best(docs, "milk")
        self.assertEqual(chosen["inventoryAvailable"], "1")

    def test_to_row_maps_aisle_and_product_fields(self):
        doc = {
            "name": "Test Milk",
            "pid": "123",
            "upc": "000123",
            "aisleName": "Milk & Cream|1_11_4",
            "aisleLocation": "Aisle 16",
            "departmentName": "Dairy, Eggs & Cheese",
            "shelfName": "Milk",
            "inventoryAvailable": "1",
            "price": 2.5,
            "labels": [{"labelName": "1 ga"}],
            "imageUrl": "https://example.test/milk.jpg",
        }
        store = {"store_id": "1234", "url": "https://example.test/store"}
        now = utcnow()

        row = safeway.to_row(doc, "Milk", "milk", store, now)

        self.assertEqual(row["status"], "found")
        self.assertEqual(row["aisle"], "Aisle 16")
        self.assertEqual(row["aisle_name"], "Milk & Cream")
        self.assertEqual(row["department"], "Dairy, Eggs & Cheese")
        self.assertEqual(row["shelf_name"], "Milk")
        self.assertEqual(row["price"], 2.5)
        self.assertEqual(row["size"], "1 gal")
        self.assertEqual(row["size_quantity"], 128.0)
        self.assertEqual(row["size_unit"], "fl_oz")
        self.assertAlmostEqual(row["price_per_unit"], 2.5 / 128)
        self.assertEqual(row["price_per_unit_label"], "$/fl oz")
        self.assertEqual(json.loads(row["alternatives"]), [])
        self.assertTrue(row["in_stock"])
        self.assertEqual(row["store_id"], "1234")
        self.assertEqual(row["cached_at"], now)

    def test_to_row_serializes_alternatives(self):
        doc = {
            "name": "Test Milk",
            "price": 2.5,
            "dispItemSizeQty": "1.0",
            "dispUnitOfMeasure": "GA",
        }
        store = {"store_id": "1234", "url": "https://example.test/store"}
        alternatives = [{"product_name": "Other Milk", "price_per_unit": 0.02}]

        row = safeway.to_row(
            doc, "Milk", "milk", store, utcnow(), alternatives=alternatives
        )

        self.assertEqual(json.loads(row["alternatives"]), alternatives)

    def test_build_alternatives_sorts_by_unit_price(self):
        docs = [
            {
                "name": "Brand A Salami - 7 Oz",
                "price": 7.0,
                "itemSizeQty": "7",
                "unitOfMeasure": "OZ",
                "inventoryAvailable": "1",
            },
            {
                "name": "Brand B Salami - 10 Oz",
                "price": 8.0,
                "itemSizeQty": "10",
                "unitOfMeasure": "OZ",
                "inventoryAvailable": "1",
                "imageUrl": "https://example.test/salami.jpg",
            },
            {
                "name": "Mystery Salami",
                "price": 2.99,
                "inventoryAvailable": "0",
            },
        ]

        options = safeway.build_alternatives(docs)

        self.assertEqual(len(options), 3)
        self.assertEqual(
            [option["product_name"] for option in options],
            ["Brand B Salami - 10 Oz", "Brand A Salami - 7 Oz", "Mystery Salami"],
        )
        self.assertAlmostEqual(options[0]["price_per_unit"], 0.8)
        self.assertEqual(options[0]["price_per_unit_display"], "$0.800/oz")
        self.assertEqual(options[0]["image_url"], "https://example.test/salami.jpg")
        self.assertIsNone(options[-1]["price_per_unit"])

    def test_not_found_row_has_no_location(self):
        store = {"store_id": "1234", "url": "https://example.test/store"}
        row = safeway.not_found_row("Mystery", "mystery", store, utcnow())
        self.assertEqual(row["status"], "not_found")
        self.assertIsNone(row["aisle"])
        self.assertIsNone(row["product_name"])


class SafewayStoreConfigTests(unittest.TestCase):
    def test_resolve_store_requires_store_url(self):
        from app import config

        old_url = config.SAFEWAY_STORE_URL
        old_cache = safeway._store_cache
        try:
            config.SAFEWAY_STORE_URL = ""
            safeway._store_cache = None
            with self.assertRaisesRegex(
                safeway.SafewayError, "SAFEWAY_STORE_URL is not set"
            ):
                safeway.resolve_store()
        finally:
            config.SAFEWAY_STORE_URL = old_url
            safeway._store_cache = old_cache


if __name__ == "__main__":
    unittest.main()

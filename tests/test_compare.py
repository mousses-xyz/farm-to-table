import unittest
from unittest.mock import patch

from app import service


def safeway_data():
    return {
        "retailer": "safeway",
        "store": {"label": "Safeway — Test Store"},
        "items": [
            {
                "ingredient": "Milk",
                "status": "found",
                "retailer": "safeway",
                "product_name": "Safeway Whole Milk",
                "pid": "s1",
                "price": 3.49,
                "size": "1 gal",
                "price_per_unit": 0.0273,
                "price_per_unit_display": "$0.027/fl oz",
                "in_stock": True,
                "alternatives": [
                    {
                        "retailer": "safeway",
                        "product_name": "Safeway Whole Milk",
                        "pid": "s1",
                        "price": 3.49,
                        "size": "1 gal",
                        "price_per_unit": 0.0273,
                        "price_per_unit_display": "$0.027/fl oz",
                        "in_stock": True,
                    },
                    {
                        "retailer": "safeway",
                        "product_name": "Safeway Organic Milk",
                        "pid": "s2",
                        "price": 5.99,
                        "size": "1 gal",
                        "price_per_unit": 0.0468,
                        "price_per_unit_display": "$0.047/fl oz",
                        "in_stock": True,
                    },
                ],
            }
        ],
    }


def costco_data():
    return {
        "retailer": "costco",
        "store": {"label": "Costco — Test Warehouse"},
        "items": [
            {
                "ingredient": "Milk",
                "status": "found",
                "retailer": "costco",
                "product_name": "Kirkland Whole Milk",
                "pid": "c1",
                "price": 5.44,
                "size": "2 gal",
                "price_per_unit": 0.02125,
                "price_per_unit_display": "$0.021/fl oz",
                "in_stock": True,
                "in_store": True,
                "online_only": False,
                "warehouse_only": False,
                "channel": "warehouse",
                "alternatives": [
                    {
                        "retailer": "costco",
                        "product_name": "Kirkland Whole Milk",
                        "pid": "c1",
                        "price": 5.44,
                        "size": "2 gal",
                        "price_per_unit": 0.02125,
                        "price_per_unit_display": "$0.021/fl oz",
                        "in_stock": True,
                        "in_store": True,
                        "online_only": False,
                        "warehouse_only": False,
                        "channel": "warehouse",
                    },
                    {
                        "retailer": "costco",
                        "product_name": "Kirkland Organic Milk",
                        "pid": "c2",
                        "price": 7.99,
                        "size": "2 gal",
                        "price_per_unit": 0.0312,
                        "price_per_unit_display": "$0.031/fl oz",
                        "in_stock": None,
                        "in_store": False,
                        "online_only": True,
                        "warehouse_only": False,
                        "channel": "online",
                    },
                ],
            }
        ],
    }


RETAILERS = [
    {"id": "safeway", "name": "Safeway", "configured": True},
    {"id": "costco", "name": "Costco", "configured": True},
]


class CompareStoresTests(unittest.TestCase):
    def test_merges_options_and_marks_best(self):
        def fake_lookup(text, retailer):
            return safeway_data() if retailer == "safeway" else costco_data()

        with patch.object(service, "list_retailers", return_value=RETAILERS), patch.object(
            service, "lookup_text", side_effect=fake_lookup
        ):
            result = service.compare_stores("Milk")

        self.assertEqual(result["summary"]["total"], 1)
        self.assertEqual(result["summary"]["found"], 1)
        self.assertEqual(len(result["items"]), 1)

        item = result["items"][0]
        self.assertEqual(item["ingredient"], "Milk")
        self.assertEqual(len(item["options"]), 4)

        self.assertEqual(item["stores"]["safeway"]["pid"], "s1")
        self.assertEqual(item["stores"]["costco_warehouse"]["pid"], "c1")
        self.assertEqual(item["stores"]["costco_online"]["pid"], "c2")
        self.assertEqual(item["best"]["pid"], "c1")

        self.assertAlmostEqual(result["summary"]["cheapest_total"], 5.44)
        self.assertAlmostEqual(
            result["summary"]["store_totals"]["safeway"], 3.49
        )
        self.assertAlmostEqual(
            result["summary"]["store_totals"]["costco_warehouse"], 5.44
        )
        self.assertAlmostEqual(
            result["summary"]["store_totals"]["costco_online"], 7.99
        )

        labels = {retailer["id"]: retailer["label"] for retailer in result["retailers"]}
        self.assertEqual(labels["safeway"], "Safeway — Test Store")
        self.assertEqual(labels["costco"], "Costco — Test Warehouse")

    def test_retailer_error_does_not_hide_other_results(self):
        def fake_lookup(text, retailer):
            if retailer == "safeway":
                return safeway_data()
            raise service.costco.CostcoError("Same-Day unavailable")

        with patch.object(service, "list_retailers", return_value=RETAILERS), patch.object(
            service, "lookup_text", side_effect=fake_lookup
        ):
            result = service.compare_stores("Milk")

        self.assertEqual(result["summary"]["found"], 1)
        self.assertEqual(len(result["items"][0]["options"]), 2)
        self.assertIn("Same-Day unavailable", result["retailers"][1]["error"])

    def test_requires_a_configured_retailer(self):
        with patch.object(
            service,
            "list_retailers",
            return_value=[
                {"id": "safeway", "name": "Safeway", "configured": False},
                {"id": "costco", "name": "Costco", "configured": False},
            ],
        ):
            with self.assertRaisesRegex(ValueError, "No configured retailers"):
                service.compare_stores("Milk")

    def test_empty_text_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one ingredient"):
            service.compare_stores("   ")


if __name__ == "__main__":
    unittest.main()

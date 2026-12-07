import unittest

from app import size


class ParseSizeTextTests(unittest.TestCase):
    def test_weight_ounces(self):
        parsed = size.parse_size_text("16 oz")
        self.assertEqual(parsed["label"], "16 oz")
        self.assertEqual(parsed["quantity"], 16.0)
        self.assertEqual(parsed["unit"], "oz")

    def test_pounds_convert_to_ounces(self):
        parsed = size.parse_size_text("2 lb")
        self.assertEqual(parsed["label"], "2 lb")
        self.assertEqual(parsed["quantity"], 32.0)
        self.assertEqual(parsed["unit"], "oz")

    def test_gallons_convert_to_fluid_ounces(self):
        parsed = size.parse_size_text("1 gal")
        self.assertEqual(parsed["label"], "1 gal")
        self.assertEqual(parsed["quantity"], 128.0)
        self.assertEqual(parsed["unit"], "fl_oz")

    def test_multipack_volume_is_multiplied(self):
        parsed = size.parse_size_text("12-12 Fl. Oz.")
        self.assertEqual(parsed["quantity"], 144.0)
        self.assertEqual(parsed["unit"], "fl_oz")

    def test_count(self):
        parsed = size.parse_size_text("12 ct")
        self.assertEqual(parsed["label"], "12 ct")
        self.assertEqual(parsed["quantity"], 12.0)
        self.assertEqual(parsed["unit"], "ct")

    def test_each(self):
        parsed = size.parse_size_text("Each")
        self.assertEqual(parsed["label"], "each")
        self.assertEqual(parsed["quantity"], 1.0)
        self.assertEqual(parsed["unit"], "ea")

    def test_non_size_text(self):
        self.assertIsNone(size.parse_size_text("SNAP"))
        self.assertIsNone(size.parse_size_text("2% Milkfat"))

    def test_product_name_with_size(self):
        parsed = size.parse_size_text("Coca-Cola Soda Pop Classic - 12-12 Fl. Oz.")
        self.assertEqual(parsed["quantity"], 144.0)
        self.assertEqual(parsed["unit"], "fl_oz")

    def test_name_with_gallon_and_fluid_ounces(self):
        parsed = size.parse_size_text("Lucerne Milk Whole 1 Gallon - 128 Fl. Oz.")
        self.assertEqual(parsed["quantity"], 128.0)
        self.assertEqual(parsed["unit"], "fl_oz")


class SizeFromDocTests(unittest.TestCase):
    def test_milk_uses_display_size(self):
        parsed = size.size_from_doc(
            {
                "dispItemSizeQty": "1.0",
                "dispUnitOfMeasure": "GA",
                "unitOfMeasure": "GA",
            }
        )
        self.assertEqual(parsed["label"], "1 gal")
        self.assertEqual(parsed["quantity"], 128.0)
        self.assertEqual(parsed["unit"], "fl_oz")

    def test_butter_uses_display_size(self):
        parsed = size.size_from_doc(
            {"dispItemSizeQty": "16.0", "dispUnitOfMeasure": "OZ"}
        )
        self.assertEqual(parsed["label"], "16 oz")
        self.assertEqual(parsed["quantity"], 16.0)

    def test_eggs_use_count(self):
        parsed = size.size_from_doc(
            {"dispItemSizeQty": "12.0", "dispUnitOfMeasure": "CT"}
        )
        self.assertEqual(parsed["label"], "12 ct")
        self.assertEqual(parsed["quantity"], 12.0)
        self.assertEqual(parsed["unit"], "ct")

    def test_bread_uses_item_size_when_display_size_missing(self):
        parsed = size.size_from_doc({"itemSizeQty": "20", "unitOfMeasure": "OZ"})
        self.assertEqual(parsed["label"], "20 oz")
        self.assertEqual(parsed["quantity"], 20.0)

    def test_each_item(self):
        parsed = size.size_from_doc({"itemSizeQty": "1", "unitOfMeasure": "EA"})
        self.assertEqual(parsed["label"], "each")
        self.assertEqual(parsed["quantity"], 1.0)
        self.assertEqual(parsed["unit"], "ea")

    def test_name_size_beats_bare_each(self):
        parsed = size.size_from_doc(
            {
                "name": "Gallo Salame Deli Thin Sliced Italian Dry Salami - 7 Oz",
                "itemSizeQty": "1",
                "unitOfMeasure": "EA",
            }
        )
        self.assertEqual(parsed["label"], "7 oz")
        self.assertEqual(parsed["quantity"], 7.0)
        self.assertEqual(parsed["unit"], "oz")
        self.assertEqual(parsed["source"], "name")

    def test_structured_count_wins_over_name_weight(self):
        parsed = size.size_from_doc(
            {
                "name": "Eggs 6 oz",
                "dispItemSizeQty": "12.0",
                "dispUnitOfMeasure": "CT",
            }
        )
        self.assertEqual(parsed["label"], "12 ct")
        self.assertEqual(parsed["quantity"], 12.0)
        self.assertEqual(parsed["unit"], "ct")

    def test_sold_by_weight_uses_average_weight(self):
        parsed = size.size_from_doc(
            {
                "sellByWeight": "P",
                "averageWeight": ["3.000"],
                "unitOfMeasure": "LB",
                "itemSizeQty": "1",
            }
        )
        self.assertEqual(parsed["label"], "3 lb")
        self.assertEqual(parsed["quantity"], 48.0)
        self.assertEqual(parsed["unit"], "oz")

    def test_produce_average_weight(self):
        parsed = size.size_from_doc(
            {
                "sellByWeight": "W",
                "averageWeight": ["0.500"],
                "unitOfMeasure": "LB",
            }
        )
        self.assertEqual(parsed["label"], "0.5 lb")
        self.assertEqual(parsed["quantity"], 8.0)
        self.assertEqual(parsed["unit"], "oz")

    def test_soda_uses_total_fluid_ounces(self):
        parsed = size.size_from_doc(
            {"dispItemSizeQty": "144.0", "dispUnitOfMeasure": "fl oz"}
        )
        self.assertEqual(parsed["label"], "144 fl oz")
        self.assertEqual(parsed["quantity"], 144.0)
        self.assertEqual(parsed["unit"], "fl_oz")

    def test_label_fallback(self):
        parsed = size.size_from_doc(
            {
                "name": "Mystery",
                "labels": [
                    {"labelName": "SNAP"},
                    {"labelName": "More sizes and styles"},
                    {"labelName": "16 oz"},
                ],
            }
        )
        self.assertEqual(parsed["label"], "16 oz")
        self.assertEqual(parsed["source"], "label")

    def test_no_size(self):
        parsed = size.size_from_doc(
            {"name": "Mystery", "labels": [{"labelName": "SNAP"}]}
        )
        self.assertIsNone(parsed)


class UnitPriceTests(unittest.TestCase):
    def _unit_price(self, doc):
        return size.price_per_unit_from_doc(doc, size.size_from_doc(doc))

    def test_milk_fluid_ounce_price(self):
        result = self._unit_price(
            {
                "price": 2.59,
                "dispItemSizeQty": "1.0",
                "dispUnitOfMeasure": "GA",
            }
        )
        self.assertAlmostEqual(result["value"], 2.59 / 128)
        self.assertEqual(result["label"], "$/fl oz")
        self.assertEqual(size.format_unit_price(result["value"], result["label"]), "$0.020/fl oz")

    def test_butter_ounce_price(self):
        result = self._unit_price(
            {"price": 3.49, "dispItemSizeQty": "16.0", "dispUnitOfMeasure": "OZ"}
        )
        self.assertAlmostEqual(result["value"], 3.49 / 16)
        self.assertEqual(size.format_unit_price(result["value"], result["label"]), "$0.218/oz")

    def test_egg_count_price(self):
        result = self._unit_price(
            {"price": 2.29, "dispItemSizeQty": "12.0", "dispUnitOfMeasure": "CT"}
        )
        self.assertAlmostEqual(result["value"], 2.29 / 12)
        self.assertEqual(result["label"], "$/ct")
        self.assertEqual(size.format_unit_price(result["value"], result["label"]), "$0.191/ct")

    def test_weight_item_uses_total_weight(self):
        result = self._unit_price(
            {
                "price": 14.97,
                "sellByWeight": "P",
                "averageWeight": ["3.000"],
                "unitOfMeasure": "LB",
            }
        )
        self.assertAlmostEqual(result["value"], 14.97 / 48)
        self.assertEqual(result["label"], "$/oz")

    def test_safeway_price_per_fallback(self):
        result = self._unit_price(
            {
                "price": 4.99,
                "pricePer": 0.25,
                "unitQuantity": "OUNCE",
                "name": "Mystery",
            }
        )
        self.assertAlmostEqual(result["value"], 0.25)
        self.assertEqual(result["label"], "$/oz")

    def test_price_per_pounds_fallback(self):
        result = self._unit_price(
            {
                "price": 4.99,
                "pricePer": 4.99,
                "unitQuantity": "LB",
                "name": "Mystery",
            }
        )
        self.assertAlmostEqual(result["value"], 4.99 / 16)
        self.assertEqual(result["label"], "$/oz")

    def test_price_per_dozen_fallback(self):
        result = self._unit_price(
            {
                "price": 2.29,
                "pricePer": 2.29,
                "unitQuantity": "DOZEN",
                "name": "Mystery",
            }
        )
        self.assertAlmostEqual(result["value"], 2.29 / 12)
        self.assertEqual(result["label"], "$/ct")

    def test_each_uses_ounce_price_per_when_available(self):
        result = self._unit_price(
            {
                "name": "Mystery Deli Meat",
                "price": 5.99,
                "pricePer": 0.86,
                "unitQuantity": "OUNCE",
                "itemSizeQty": "1",
                "unitOfMeasure": "EA",
            }
        )
        self.assertAlmostEqual(result["value"], 0.86)
        self.assertEqual(result["label"], "$/oz")

    def test_salami_uses_name_size_for_unit_price(self):
        result = self._unit_price(
            {
                "name": "Gallo Salame Deli Thin Sliced Italian Dry Salami - 7 Oz",
                "price": 5.99,
                "pricePer": 0.86,
                "unitQuantity": "OUNCE",
                "itemSizeQty": "1",
                "unitOfMeasure": "EA",
            }
        )
        self.assertAlmostEqual(result["value"], 5.99 / 7)
        self.assertEqual(result["label"], "$/oz")

    def test_missing_price(self):
        self.assertIsNone(self._unit_price({"dispItemSizeQty": "16.0", "dispUnitOfMeasure": "OZ"}))

    def test_format_no_value(self):
        self.assertIsNone(size.format_unit_price(None, "$/oz"))


if __name__ == "__main__":
    unittest.main()

import unittest

from app.sorting import location_sort_key, sort_items


class SortingTests(unittest.TestCase):
    def test_numbered_aisles_sort_numerically(self):
        self.assertLess(location_sort_key("Aisle 2"), location_sort_key("Aisle 16"))
        self.assertLess(location_sort_key("Aisle 2A"), location_sort_key("Aisle 2B"))

    def test_named_departments_come_before_aisles(self):
        self.assertLess(location_sort_key("Produce"), location_sort_key("Aisle 1"))

    def test_unknown_sorts_last(self):
        self.assertGreater(
            location_sort_key("Garden Center"), location_sort_key("Aisle 99")
        )

    def test_sort_by_location_then_ingredient_name(self):
        items = [
            {"ingredient": "Milk", "aisle": "Aisle 16"},
            {"ingredient": "Bread", "aisle": "Aisle 2"},
            {"ingredient": "Apples", "aisle": "Produce"},
            {"ingredient": "Eggs", "aisle": "Aisle 2"},
        ]
        self.assertEqual(
            [item["ingredient"] for item in sort_items(items)],
            ["Apples", "Bread", "Eggs", "Milk"],
        )


if __name__ == "__main__":
    unittest.main()

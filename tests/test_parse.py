import unittest

from app import parse


class ParseTests(unittest.TestCase):
    def test_comma_and_newline_input(self):
        text = "Milk, ground meat, parmesan\nLasagna noodles"
        self.assertEqual(
            parse.parse_text(text),
            ["Milk", "ground meat", "parmesan", "Lasagna noodles"],
        )

    def test_list_prefixes(self):
        text = "1. Milk\n2) Bread\n3- Eggs\n- Butter\n* Jam\n[ ] Cheese\n[x] Coffee"
        self.assertEqual(
            parse.parse_text(text),
            ["Milk", "Bread", "Eggs", "Butter", "Jam", "Cheese", "Coffee"],
        )

    def test_case_insensitive_dedupe_preserves_first_spelling(self):
        text = "Milk\nmilk\n  MILK  \nEggs"
        self.assertEqual(parse.parse_text(text), ["Milk", "Eggs"])

    def test_empty_input(self):
        self.assertEqual(parse.parse_text(""), [])
        self.assertEqual(parse.parse_text("\n\n  \n"), [])

    def test_ingredient_key(self):
        self.assertEqual(parse.ingredient_key("  Ground   Meat "), "ground meat")


if __name__ == "__main__":
    unittest.main()

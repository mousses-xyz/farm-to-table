import tempfile
import unittest
from pathlib import Path

from app import config, recipes


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"

    def tearDown(self):
        config.DB_PATH = self.old_path
        self.temp_dir.cleanup()

    def test_create_and_list(self):
        recipe = recipes.create_recipe(
            {"name": "  Lasagna  ", "ingredients": "noodles\ncheese, sauce"}
        )

        self.assertTrue(recipe["recipe_id"])
        self.assertEqual(recipe["name"], "Lasagna")
        self.assertEqual(recipe["ingredients"], "noodles\ncheese, sauce")
        self.assertEqual(recipe["parsed_ingredients"], ["noodles", "cheese", "sauce"])
        self.assertEqual(recipe["ingredient_count"], 3)
        self.assertTrue(recipe["created_at"])

        listing = recipes.list_recipes()
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["recipe_id"], recipe["recipe_id"])

    def test_list_is_sorted_by_name(self):
        recipes.create_recipe({"name": "Zucchini", "ingredients": "zucchini"})
        recipes.create_recipe({"name": "apple pie", "ingredients": "apples"})

        names = [recipe["name"] for recipe in recipes.list_recipes()]
        self.assertEqual(names, ["apple pie", "Zucchini"])

    def test_update_preserves_created_at(self):
        created = recipes.create_recipe(
            {"name": "Soup", "ingredients": "carrots, celery"}
        )
        updated = recipes.update_recipe(
            created["recipe_id"],
            {"name": "Better Soup", "ingredients": "carrots\ncelery\nstock"},
        )

        self.assertEqual(updated["recipe_id"], created["recipe_id"])
        self.assertEqual(updated["name"], "Better Soup")
        self.assertEqual(updated["created_at"], created["created_at"])
        self.assertEqual(updated["ingredient_count"], 3)

    def test_delete(self):
        recipe = recipes.create_recipe({"name": "Toast", "ingredients": "bread"})
        recipes.delete_recipe(recipe["recipe_id"])
        self.assertEqual(recipes.list_recipes(), [])

    def test_missing_recipe_raises(self):
        with self.assertRaises(recipes.RecipeNotFound):
            recipes.update_recipe("missing", {"name": "X", "ingredients": "y"})
        with self.assertRaises(recipes.RecipeNotFound):
            recipes.delete_recipe("missing")

    def test_validation(self):
        with self.assertRaises(ValueError):
            recipes.create_recipe({"name": "", "ingredients": "milk"})
        with self.assertRaises(ValueError):
            recipes.create_recipe({"name": "Milk", "ingredients": "  "})
        with self.assertRaises(ValueError):
            recipes.create_recipe({"name": "Milk", "ingredients": " , "})
        with self.assertRaises(ValueError):
            recipes.create_recipe({"name": "x" * 121, "ingredients": "milk"})
        with self.assertRaises(ValueError):
            recipes.create_recipe(None)


if __name__ == "__main__":
    unittest.main()

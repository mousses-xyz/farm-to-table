import tempfile
import unittest
from pathlib import Path

from app import config
from app.web import create_app


class WebRecipeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"
        self.app = create_app()
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()

    def tearDown(self):
        config.DB_PATH = self.old_path
        self.temp_dir.cleanup()

    def test_recipe_crud_api(self):
        response = self.client.get("/api/recipes")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"recipes": []})

        invalid = self.client.post(
            "/api/recipes", json={"name": "", "ingredients": "milk"}
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("name", invalid.get_json()["error"].lower())

        created = self.client.post(
            "/api/recipes",
            json={"name": "Pancakes", "ingredients": "flour, eggs, milk"},
        )
        self.assertEqual(created.status_code, 201)
        recipe = created.get_json()["recipe"]
        self.assertEqual(recipe["ingredient_count"], 3)

        listing = self.client.get("/api/recipes").get_json()["recipes"]
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["name"], "Pancakes")

        updated = self.client.put(
            f"/api/recipes/{recipe['recipe_id']}",
            json={"name": "Buttermilk Pancakes", "ingredients": "flour\neggs\nmilk"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["recipe"]["name"], "Buttermilk Pancakes")

        deleted = self.client.delete(f"/api/recipes/{recipe['recipe_id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/recipes").get_json()["recipes"], [])

        missing = self.client.delete(f"/api/recipes/{recipe['recipe_id']}")
        self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()

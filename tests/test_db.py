import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from app import config, db
from app.timeutil import utcnow


def make_row(cache_key="1234:milk", cached_at=None):
    return {
        "cache_key": cache_key,
        "ingredient": "Milk",
        "query": "milk",
        "status": "found",
        "product_name": "Test Milk",
        "pid": "123",
        "upc": "000123",
        "department": "Dairy",
        "aisle": "Aisle 16",
        "aisle_name": "Milk & Cream",
        "shelf_name": "Milk",
        "price": 2.5,
        "size": "1 ga",
        "in_stock": True,
        "image_url": None,
        "store_id": "1234",
        "store_url": "https://example.test/store",
        "cached_at": cached_at or utcnow(),
    }


class DbTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = config.DB_PATH
        config.DB_PATH = Path(self.temp_dir.name) / "test.duckdb"

    def tearDown(self):
        config.DB_PATH = self.old_path
        self.temp_dir.cleanup()

    def test_upsert_and_get(self):
        db.upsert(make_row())
        rows = db.get_many(["1234:milk"])
        self.assertIn("1234:milk", rows)
        self.assertEqual(rows["1234:milk"]["product_name"], "Test Milk")
        self.assertEqual(rows["1234:milk"]["aisle"], "Aisle 16")

    def test_upsert_updates_existing_row(self):
        db.upsert(make_row())
        updated = make_row()
        updated["product_name"] = "Better Milk"
        db.upsert(updated)

        rows = db.get_many(["1234:milk"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows["1234:milk"]["product_name"], "Better Milk")

    def test_stale_detection_and_refresh(self):
        old = utcnow() - timedelta(days=40)
        db.upsert(make_row(cached_at=old))

        stats = db.stats("1234", 30)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["stale"], 1)
        self.assertEqual(len(db.stale_rows("1234", 30)), 1)

        db.upsert(make_row(cached_at=utcnow()))
        stats = db.stats("1234", 30)
        self.assertEqual(stats["stale"], 0)
        self.assertEqual(len(db.stale_rows("1234", 30)), 0)

    def test_get_many_empty(self):
        self.assertEqual(db.get_many([]), {})


if __name__ == "__main__":
    unittest.main()

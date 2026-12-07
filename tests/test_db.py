import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import duckdb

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
        "size_quantity": 128.0,
        "size_unit": "fl_oz",
        "price_per_unit": 0.0195,
        "price_per_unit_label": "$/fl oz",
        "alternatives": '[{"product_name":"Other Milk"}]',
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
        self.assertEqual(
            rows["1234:milk"]["alternatives"], '[{"product_name":"Other Milk"}]'
        )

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

    def test_migrates_old_schema(self):
        con = duckdb.connect(str(config.DB_PATH))
        con.execute(
            """
            CREATE TABLE ingredient_cache (
                cache_key VARCHAR PRIMARY KEY,
                ingredient VARCHAR NOT NULL,
                query VARCHAR,
                status VARCHAR NOT NULL,
                product_name VARCHAR,
                pid VARCHAR,
                upc VARCHAR,
                department VARCHAR,
                aisle VARCHAR,
                aisle_name VARCHAR,
                shelf_name VARCHAR,
                price DOUBLE,
                size VARCHAR,
                in_stock BOOLEAN,
                image_url VARCHAR,
                store_id VARCHAR NOT NULL,
                store_url VARCHAR,
                cached_at TIMESTAMP NOT NULL
            )
            """
        )
        con.execute(
            "INSERT INTO ingredient_cache VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                "1234:milk",
                "Milk",
                "milk",
                "found",
                "Test Milk",
                "1",
                "000",
                "Dairy",
                "Aisle 16",
                "Milk & Cream",
                "Milk",
                2.59,
                "1 gal",
                True,
                None,
                "1234",
                "https://example.test/store",
                utcnow(),
            ],
        )
        con.close()

        rows = db.get_many(["1234:milk"])
        self.assertIn("size_quantity", rows["1234:milk"])
        self.assertIsNone(rows["1234:milk"]["size_quantity"])
        self.assertIn("alternatives", rows["1234:milk"])
        self.assertIsNone(rows["1234:milk"]["alternatives"])

        updated = make_row("1234:milk")
        updated["size_quantity"] = 128.0
        updated["size_unit"] = "fl_oz"
        updated["price_per_unit"] = 2.59 / 128
        updated["price_per_unit_label"] = "$/fl oz"
        db.upsert(updated)

        row = db.get_many(["1234:milk"])["1234:milk"]
        self.assertEqual(row["size_quantity"], 128.0)
        self.assertEqual(row["price_per_unit_label"], "$/fl oz")


if __name__ == "__main__":
    unittest.main()

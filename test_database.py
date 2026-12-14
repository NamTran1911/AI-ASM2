import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine

from app import database


class PersistentOrderStorageTests(unittest.TestCase):
    def test_create_and_update_survive_separate_database_reads(self):
        engine = create_engine("sqlite://")
        try:
            with tempfile.TemporaryDirectory(prefix="orderai_db_test_") as temp_dir:
                orders_path = str(Path(temp_dir) / "orders.csv")
                logs_path = str(Path(temp_dir) / "logs.csv")
                database._write_rows(
                    orders_path,
                    database.ORDER_FIELDS,
                    [
                        {
                            "order_id": 40,
                            "customer_name": "Seed Data",
                            "product_description": "Existing CSV order",
                            "priority": "Medium",
                            "status": "Pending",
                            "created_at": "2026-01-01 10:00:00",
                            "updated_at": "2026-01-01 10:00:00",
                        }
                    ],
                )
                database._ensure_csv_file(logs_path, database.ORDER_LOG_FIELDS)

                with patch.object(database, "_database_engine", engine):
                    with patch.object(database, "_database_ready", False):
                        with patch.object(database, "get_orders_csv_path", return_value=orders_path):
                            with patch.object(database, "get_order_logs_csv_path", return_value=logs_path):
                                created = database.create_order(
                                    customer_name="Persistence Test",
                                    product_description="Giao hàng cần lưu bền vững",
                                    priority="High",
                                )
                                updated = database.update_order(
                                    order_id=int(created["order_id"]),
                                    status="Completed",
                                )
                                reloaded = database.get_order(int(created["order_id"]))

                                self.assertIsNotNone(updated)
                                self.assertIsNotNone(reloaded)
                                self.assertEqual(reloaded["customer_name"], "Persistence Test")
                                self.assertEqual(reloaded["status"], "Completed")
                                self.assertEqual(int(created["order_id"]), 41)
                                self.assertEqual(database.get_order(40)["customer_name"], "Seed Data")
                                self.assertEqual(len(database.list_orders()), 2)
        finally:
            engine.dispose()

    def test_csv_backend_still_persists_local_changes(self):
        with tempfile.TemporaryDirectory(prefix="orderai_csv_test_") as temp_dir:
            orders_path = str(Path(temp_dir) / "orders.csv")
            database._ensure_csv_file(orders_path, database.ORDER_FIELDS)

            with patch.object(database, "_database_engine", None):
                with patch.object(database, "get_orders_csv_path", return_value=orders_path):
                    created = database.create_order(
                        customer_name="CSV Test",
                        product_description="Local data persistence",
                        priority="Medium",
                    )
                    updated = database.update_order(
                        order_id=int(created["order_id"]),
                        status="Completed",
                    )
                    reloaded = database.get_order(int(created["order_id"]))

                    self.assertIsNotNone(updated)
                    self.assertIsNotNone(reloaded)
                    self.assertEqual(reloaded["status"], "Completed")

    def test_serverless_can_read_seed_csv_without_database(self):
        with tempfile.TemporaryDirectory(prefix="orderai_serverless_read_test_") as temp_dir:
            orders_path = str(Path(temp_dir) / "orders.csv")
            database._write_rows(
                orders_path,
                database.ORDER_FIELDS,
                [
                    {
                        "order_id": 7,
                        "customer_name": "Seed Data",
                        "product_description": "Initial order",
                        "priority": "Medium",
                        "status": "Pending",
                        "created_at": "2026-01-01 10:00:00",
                        "updated_at": "2026-01-01 10:00:00",
                    }
                ],
            )
            with patch.object(database, "_database_engine", None):
                with patch.object(database, "_is_serverless_readonly", return_value=True):
                    with patch.object(database, "_resolve_csv_path", return_value=orders_path):
                        orders = database.list_orders()
                        self.assertEqual(len(orders), 1)
                        self.assertEqual(orders[0]["order_id"], 7)

    def test_serverless_csv_demo_mode_allows_temporary_crud(self):
        with tempfile.TemporaryDirectory(prefix="orderai_serverless_demo_") as temp_dir:
            orders_path = str(Path(temp_dir) / "orders.csv")
            database._ensure_csv_file(orders_path, database.ORDER_FIELDS)
            with patch.object(database, "_database_engine", None):
                with patch.object(database, "_is_serverless_readonly", return_value=True):
                    with patch.object(database, "_resolve_csv_path", return_value=orders_path):
                        created = database.create_order(
                            customer_name="Demo Test",
                            product_description="Temporary serverless record",
                            priority="High",
                        )
                        updated = database.update_order(
                            order_id=int(created["order_id"]),
                            status="Completed",
                        )
                        reloaded = database.get_order(int(created["order_id"]))
                        self.assertIsNotNone(updated)
                        self.assertIsNotNone(reloaded)
                        self.assertEqual(reloaded["status"], "Completed")
                        self.assertTrue(database.get_storage_backend().startswith("CSV (temporary"))


if __name__ == "__main__":
    unittest.main()

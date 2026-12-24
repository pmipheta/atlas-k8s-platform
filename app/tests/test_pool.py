import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from atlas_incident.__main__ import load_config
from atlas_incident.postgres import PostgresStore


class PoolConfigurationTests(unittest.TestCase):
    def test_defaults_and_environment_overrides_are_parsed(self):
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory"}, clear=True):
            config = load_config()
        self.assertEqual((config.db_pool_min_size, config.db_pool_max_size, config.db_pool_timeout), (1, 10, 5.0))
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory", "DB_POOL_MIN_SIZE": "2", "DB_POOL_MAX_SIZE": "8", "DB_POOL_TIMEOUT": "2.5"}, clear=True):
            config = load_config()
        self.assertEqual((config.db_pool_min_size, config.db_pool_max_size, config.db_pool_timeout), (2, 8, 2.5))

    def test_invalid_pool_settings_fail_configuration(self):
        for overrides in ({"DB_POOL_MIN_SIZE": "20", "DB_POOL_MAX_SIZE": "10"}, {"DB_POOL_MAX_SIZE": "0"}, {"DB_POOL_TIMEOUT": "0.1"}, {"DB_POOL_MAX_SIZE": "many"}):
            with self.subTest(overrides=overrides), patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory", **overrides}, clear=True):
                with self.assertRaises(ValueError):
                    load_config()

    def test_store_constructor_rejects_invalid_pool_bounds_before_connecting(self):
        for kwargs in ({"pool_min_size": -1}, {"pool_max_size": 0}, {"pool_min_size": 5, "pool_max_size": 2}, {"pool_timeout": 0.05}, {"pool_timeout": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                PostgresStore("postgresql://unused:unused@127.0.0.1:1/unused", **kwargs)

    def test_auth_config_requires_arn_and_boolean(self):
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory", "ATLAS_AUTH_REQUIRED": "true"}, clear=True):
            with self.assertRaises(ValueError):
                load_config()
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory", "ATLAS_AUTH_REQUIRED": "maybe"}, clear=True):
            with self.assertRaises(ValueError):
                load_config()
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "memory", "ATLAS_AUTH_REQUIRED": "true", "ATLAS_AUTH_SECRET_ARN": "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:atlas-learning-ui-login-AbCdEf"}, clear=True):
            config = load_config()
        self.assertTrue(config.auth_required)
        self.assertNotIn("AbCdEf", repr(config))


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")


@unittest.skipUnless(TEST_DATABASE_URL, "set TEST_DATABASE_URL to a disposable PostgreSQL test database")
class PooledPostgresTests(unittest.TestCase):
    def test_bounded_reuse_and_close_are_enforced(self):
        store = PostgresStore(TEST_DATABASE_URL, connect_timeout=3, pool_min_size=1, pool_max_size=2, pool_timeout=2)
        try:
            store.migrate()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                warm = store.pool_stats()
                if warm["pool_size"] == 1 and warm["pool_available"] == 1:
                    break
                time.sleep(0.05)
            else:
                self.fail(f"pool did not settle at one available minimum connection: {store.pool_stats()}")
            with store._connection() as connection:
                first_pid = connection.execute("SELECT pg_backend_pid()").fetchone()["pg_backend_pid"]
            with store._connection() as connection:
                second_pid = connection.execute("SELECT pg_backend_pid()").fetchone()["pg_backend_pid"]
            self.assertEqual(first_pid, second_pid, "sequential operations should reuse the pooled connection")
            barrier = threading.Barrier(2)

            def hold(_):
                with store._connection() as connection:
                    barrier.wait(timeout=3)
                    return connection.execute("SELECT pg_backend_pid()").fetchone()["pg_backend_pid"]

            with ThreadPoolExecutor(max_workers=2) as executor:
                concurrent_pids = list(executor.map(hold, (0, 1)))
            self.assertEqual(len(set(concurrent_pids)), 2, "two concurrent checkouts should use two distinct connections")
            stats = store.pool_stats()
            self.assertLessEqual(stats["pool_size"], 2)
            self.assertEqual(store.ping(), None)
        finally:
            store.close()
            store.close()
        with self.assertRaises(RuntimeError):
            with store._connection():
                pass


if __name__ == "__main__":
    unittest.main()

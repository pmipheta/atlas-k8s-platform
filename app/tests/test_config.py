"""Configuration tests without connecting to a database."""

import os
import unittest
from unittest.mock import patch

from atlas_incident.__main__ import load_config


class ConfigurationTests(unittest.TestCase):
    def test_memory_is_default_and_requires_no_database_url(self):
        with patch.dict(os.environ, {}, clear=True):
            config = load_config()
        self.assertEqual((config.port, config.shutdown_timeout, config.store_backend), (8080, 10, "memory"))
        self.assertEqual(config.database_url, "")

    def test_postgres_requires_database_url(self):
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "postgres"}, clear=True):
            with self.assertRaisesRegex(ValueError, "DATABASE_URL is required"):
                load_config()

    def test_postgres_config_keeps_dsn_out_of_repr(self):
        secret = "postgresql://atlas:super-secret-password@database.example:5432/atlas?sslmode=require"
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "postgres", "DATABASE_URL": secret, "DB_CONNECT_TIMEOUT": "7"}, clear=True):
            config = load_config()
        self.assertEqual((config.store_backend, config.database_url, config.db_connect_timeout), ("postgres", secret, 7))
        self.assertNotIn("super-secret-password", repr(config))
        self.assertNotIn(secret, repr(config))

    def test_pod_identity_secret_reference_without_plaintext_url(self):
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:rds!db-example-AbCdEf"
        with patch.dict(os.environ, {"ATLAS_STORE_BACKEND": "postgres", "DATABASE_SECRET_ARN": arn, "DB_HOST": "database.private.example", "DB_NAME": "atlas", "DB_PORT": "5432", "AWS_REGION": "ap-southeast-2"}, clear=True):
            config = load_config()
        self.assertEqual((config.database_url, config.database_secret_arn, config.database_host, config.database_port, config.database_name, config.database_sslmode, config.aws_region), ("", arn, "database.private.example", 5432, "atlas", "require", "ap-southeast-2"))
        self.assertNotIn(arn, repr(config))

    def test_secret_reference_validation_and_mutual_exclusivity(self):
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:rds!db-example-AbCdEf"
        for env in [{"ATLAS_STORE_BACKEND": "postgres", "DATABASE_SECRET_ARN": arn}, {"ATLAS_STORE_BACKEND": "postgres", "DATABASE_SECRET_ARN": arn, "DB_HOST": "db.example", "DATABASE_URL": "postgresql://x:y@db:5432/x"}, {"ATLAS_STORE_BACKEND": "postgres", "DATABASE_SECRET_ARN": arn, "DB_HOST": "db.example", "DB_SSLMODE": "disable"}]:
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ValueError):
                    load_config()

    def test_invalid_backend_and_timeouts_are_rejected(self):
        for values, message in [
            ({"ATLAS_STORE_BACKEND": "sqlite"}, "ATLAS_STORE_BACKEND must be memory or postgres"),
            ({"DB_CONNECT_TIMEOUT": "0"}, "DB_CONNECT_TIMEOUT must be an integer from 1 to 30"),
            ({"DB_CONNECT_TIMEOUT": "31"}, "DB_CONNECT_TIMEOUT must be an integer from 1 to 30"),
            ({"DB_CONNECT_TIMEOUT": "soon"}, "DB_CONNECT_TIMEOUT must be an integer from 1 to 30"),
            ({"PORT": "70000"}, "PORT must be an integer from 1 to 65535"),
            ({"SHUTDOWN_TIMEOUT": "61s"}, "SHUTDOWN_TIMEOUT must be a positive duration"),
        ]:
            with self.subTest(values=values), patch.dict(os.environ, values, clear=True):
                with self.assertRaisesRegex(ValueError, message):
                    load_config()


if __name__ == "__main__":
    unittest.main()

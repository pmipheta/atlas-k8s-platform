"""Unit tests for privileged migration settings without contacting AWS."""

import unittest

from atlas_incident.db_migrate import load_migration_settings
from atlas_incident.aws_secrets import SecretResolutionError

ARN = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:atlas-test-AbCdEf"


class FakeClient:
    def __init__(self): self.names = []
    def get_secret_value(self, *, SecretId):
        self.names.append(SecretId)
        return {"SecretString": '{"username":"atlas_runtime","password":"LongRandomRuntimePassword-2026"}'}


class MigrationSettingsTests(unittest.TestCase):
    def test_resolves_admin_url_and_runtime_secret_without_repr_leak(self):
        client = FakeClient()
        settings = load_migration_settings({"DATABASE_ADMIN_URL": "postgresql://admin:admin-local@db.example/atlas", "DATABASE_RUNTIME_SECRET_ARN": ARN, "DB_CONNECT_TIMEOUT": "7"}, client=client)
        self.assertEqual(settings.runtime_role, "atlas_runtime")
        self.assertEqual(settings.connect_timeout, 7)
        self.assertEqual(client.names, [ARN])
        self.assertNotIn("LongRandomRuntimePassword", repr(settings))
        self.assertNotIn("admin-local", str(settings))

    def test_requires_exactly_one_admin_source_and_runtime_secret(self):
        cases = [
            {},
            {"DATABASE_ADMIN_URL": "postgresql://admin:x@db.example/atlas"},
            {"DATABASE_ADMIN_URL": "postgresql://admin:x@db.example/atlas", "DATABASE_ADMIN_SECRET_ARN": ARN, "DATABASE_RUNTIME_SECRET_ARN": ARN},
            {"DATABASE_RUNTIME_SECRET_ARN": ARN, "DATABASE_ADMIN_SECRET_ARN": ARN},
        ]
        for env in cases:
            with self.subTest(env=env), self.assertRaises(ValueError):
                load_migration_settings(env, client=FakeClient())

    def test_secret_username_must_match_requested_role(self):
        env = {"DATABASE_ADMIN_URL": "postgresql://admin:x@db.example/atlas", "DATABASE_RUNTIME_SECRET_ARN": ARN, "DATABASE_RUNTIME_ROLE": "other_role"}
        with self.assertRaisesRegex(ValueError, "username must match"):
            load_migration_settings(env, client=FakeClient())
        self.assertEqual(load_migration_settings({"DATABASE_ADMIN_URL": "postgresql://admin:x@db.example/atlas", "DATABASE_RUNTIME_SECRET_ARN": ARN}, client=FakeClient()).runtime_role, "atlas_runtime")

    def test_aws_errors_are_safe_and_do_not_echo_secret(self):
        class Failing:
            def get_secret_value(self, *, SecretId): raise RuntimeError("top-secret-password")
        with self.assertRaises(SecretResolutionError) as ctx:
            load_migration_settings({"DATABASE_ADMIN_URL": "postgresql://admin:x@db.example/atlas", "DATABASE_RUNTIME_SECRET_ARN": ARN}, client=Failing())
        self.assertNotIn("top-secret-password", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

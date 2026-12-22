"""Unit tests for safe database credential resolution without calling AWS."""

import json
import unittest
from urllib.parse import parse_qs, unquote, urlsplit

from atlas_incident.aws_secrets import SecretResolutionError, database_url_from_aws_secret

ARN = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:rds!db-example-AbCdEf"


class FakeSecretsClient:
    def __init__(self, payload=None, raises=False):
        self.payload = payload
        self.raises = raises
        self.calls = []

    def get_secret_value(self, SecretId):
        self.calls.append(SecretId)
        if self.raises:
            raise RuntimeError("sensitive upstream response must not leak")
        return {"SecretString": json.dumps(self.payload)}


class AwsSecretResolutionTests(unittest.TestCase):
    def resolve(self, client, **overrides):
        options = dict(host="database.private.example", port=5432, database="atlas", sslmode="require", connect_timeout=5, region="ap-southeast-2", client=client)
        options.update(overrides)
        return database_url_from_aws_secret(ARN, **options)

    def test_reads_only_given_arn_and_url_encodes_special_credentials(self):
        username = "atlas/app@team"
        password = "p@ss:/?#[]%+ space"
        client = FakeSecretsClient({"username": username, "password": password})
        dsn = self.resolve(client, sslmode="verify-full", connect_timeout=9)
        self.assertEqual(client.calls, [ARN])
        self.assertNotIn(password, dsn)
        parsed = urlsplit(dsn)
        self.assertEqual(parsed.scheme, "postgresql")
        self.assertEqual(unquote(parsed.username), username)
        self.assertEqual(unquote(parsed.password), password)
        self.assertEqual((parsed.hostname, parsed.port, parsed.path), ("database.private.example", 5432, "/atlas"))
        self.assertEqual(parse_qs(parsed.query), {"sslmode": ["verify-full"], "connect_timeout": ["9"]})

    def test_rejects_invalid_or_disabled_tls_configuration_before_calling_aws(self):
        for overrides in [
            {"sslmode": "disable"}, {"sslmode": "allow"}, {"host": "host;sslmode=disable"}, {"host": "https://host"},
            {"port": 0}, {"port": 70000}, {"port": True}, {"database": "atlas;drop"}, {"connect_timeout": 0}, {"region": "../bad"},
        ]:
            with self.subTest(overrides=overrides):
                options = dict(sslmode="require", client=FakeSecretsClient({"username": "u", "password": "p"}))
                options.update(overrides)
                with self.assertRaises(SecretResolutionError):
                    self.resolve(**options)

    def test_rejects_invalid_secret_payload_without_exposing_it(self):
        for payload in [None, [], {"username": "only"}, {"password": "only"}, {"username": "", "password": "sentinel"}, {"username": "u", "password": 42}]:
            with self.subTest(payload=payload):
                with self.assertRaises(SecretResolutionError) as captured:
                    self.resolve(FakeSecretsClient(payload))
                self.assertNotIn("sentinel", str(captured.exception))

    def test_rejects_invalid_arn_and_redacts_sdk_exceptions(self):
        with self.assertRaises(SecretResolutionError):
            database_url_from_aws_secret("not-an-arn", host="db.example", client=FakeSecretsClient())
        with self.assertRaises(SecretResolutionError) as captured:
            self.resolve(FakeSecretsClient(raises=True))
        self.assertNotIn("sensitive upstream", str(captured.exception))


if __name__ == "__main__":
    unittest.main()

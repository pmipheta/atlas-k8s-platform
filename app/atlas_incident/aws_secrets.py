"""Resolve PostgreSQL runtime credentials through AWS Secrets Manager.

EKS Pod Identity supplies short-lived AWS credentials to the SDK credential
provider chain. This module never logs or serializes a secret value or DSN.
A boto3 client may be injected for unit tests without contacting AWS.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

DEFAULT_AWS_REGION = "ap-southeast-2"
_SECRET_ARN = re.compile(r"^arn:aws:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@!-]+$")
_HOSTNAME = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_DB_NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
_ALLOWED_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})


class SecretResolutionError(RuntimeError):
    """Safe failure raised when database credentials cannot be resolved."""


def database_url_from_aws_secret(
    secret_arn: str,
    *,
    host: str,
    port: int = 5432,
    database: str = "atlas",
    sslmode: str = "require",
    connect_timeout: int = 5,
    region: str = DEFAULT_AWS_REGION,
    client: Any | None = None,
) -> str:
    """Read one JSON secret and return a URL-encoded PostgreSQL TLS DSN.

    The returned URL is sensitive because it contains the password. It must
    only be passed in memory to the PostgreSQL driver, never printed or saved.
    """
    if not isinstance(secret_arn, str) or not _SECRET_ARN.fullmatch(secret_arn):
        raise SecretResolutionError("invalid database secret ARN")
    if not isinstance(host, str) or not _HOSTNAME.fullmatch(host):
        raise SecretResolutionError("invalid database host")
    if isinstance(port, bool) or not isinstance(port, int) or port < 1 or port > 65535:
        raise SecretResolutionError("invalid database port")
    if not isinstance(database, str) or not _DB_NAME.fullmatch(database):
        raise SecretResolutionError("invalid database name")
    if sslmode not in _ALLOWED_SSLMODES:
        raise SecretResolutionError("database TLS mode must require, verify-ca, or verify-full")
    if isinstance(connect_timeout, bool) or not isinstance(connect_timeout, int) or connect_timeout < 1 or connect_timeout > 30:
        raise SecretResolutionError("database connect timeout must be from 1 to 30 seconds")
    if not isinstance(region, str) or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region):
        raise SecretResolutionError("invalid AWS region")

    try:
        if client is None:
            import boto3  # Lazy: memory-mode tests need no AWS SDK dependency loaded.

            client = boto3.client("secretsmanager", region_name=region)
        response = client.get_secret_value(SecretId=secret_arn)
        raw = response.get("SecretString")
        if not isinstance(raw, str):
            raise ValueError("secret has no SecretString")
        payload = json.loads(raw)
        username = payload.get("username")
        password = payload.get("password")
        if not isinstance(username, str) or not username or not isinstance(password, str) or not password:
            raise ValueError("secret payload is missing username or password")
    except Exception as exc:
        # Do not include AWS response bodies, credentials, or DSNs in the error.
        raise SecretResolutionError("could not resolve database credentials from AWS Secrets Manager") from None

    user = quote(username, safe="")
    password_part = quote(password, safe="")
    db = quote(database, safe="")
    return f"postgresql://{user}:{password_part}@{host}:{port}/{db}?sslmode={sslmode}&connect_timeout={connect_timeout}"

def credentials_from_aws_secret(
    secret_arn: str,
    *,
    region: str = DEFAULT_AWS_REGION,
    client: Any | None = None,
) -> tuple[str, str]:
    """Return a validated username/password pair from a JSON AWS secret.

    Used by the migration job for the separately stored restricted runtime
    credential. No secret value is included in raised errors.
    """
    if not isinstance(secret_arn, str) or not _SECRET_ARN.fullmatch(secret_arn):
        raise SecretResolutionError("invalid database secret ARN")
    if not isinstance(region, str) or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region):
        raise SecretResolutionError("invalid AWS region")
    try:
        if client is None:
            import boto3

            client = boto3.client("secretsmanager", region_name=region)
        response = client.get_secret_value(SecretId=secret_arn)
        raw = response.get("SecretString")
        if not isinstance(raw, str):
            raise ValueError("secret has no SecretString")
        payload = json.loads(raw)
        username = payload.get("username")
        password = payload.get("password")
        if not isinstance(username, str) or not username or not isinstance(password, str) or not password:
            raise ValueError("secret payload is missing username or password")
        return username, password
    except Exception:
        raise SecretResolutionError("could not resolve database credentials from AWS Secrets Manager") from None

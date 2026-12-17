"""Container entrypoint for Atlas Incident API."""

from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass

import uvicorn

from . import __version__
from .api import configure_logging, create_app


@dataclass(frozen=True)
class Config:
    port: int
    shutdown_timeout: int


def load_config() -> Config:
    raw_port = os.getenv("PORT", "8080").strip() or "8080"
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("PORT must be an integer from 1 to 65535") from exc
    if port < 1 or port > 65535:
        raise ValueError("PORT must be an integer from 1 to 65535")

    raw_timeout = os.getenv("SHUTDOWN_TIMEOUT", "10s").strip() or "10s"
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)s", raw_timeout)
    if not match:
        raise ValueError("SHUTDOWN_TIMEOUT must be a positive duration no greater than 60s")
    seconds = float(match.group(1))
    if seconds <= 0 or seconds > 60:
        raise ValueError("SHUTDOWN_TIMEOUT must be a positive duration no greater than 60s")
    return Config(port=port, shutdown_timeout=max(1, math.ceil(seconds)))


class AtlasServer(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, draining: object) -> None:
        super().__init__(config)
        self._draining = draining

    def handle_exit(self, sig: int, frame: object) -> None:
        if hasattr(self._draining, "set"):
            self._draining.set()
        super().handle_exit(sig, frame)


def main() -> None:
    configure_logging()
    logger = logging.getLogger("atlas_incident.main")
    try:
        cfg = load_config()
    except ValueError as exc:
        logger.error("configuration_error", extra={"fields": {"error": str(exc)}})
        raise SystemExit(2) from exc
    version = os.getenv("ATLAS_VERSION", __version__)
    app = create_app(version=version)
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=cfg.port,
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=cfg.shutdown_timeout,
    )
    server = AtlasServer(config, app.state.draining)
    server.run()


if __name__ == "__main__":
    main()

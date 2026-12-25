"""FastAPI application for Atlas Incident API."""

from __future__ import annotations

import inspect
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import AuthSettings, verify_basic_authorization
from .domain import (
    Incident,
    IncidentUpdate,
    Service,
    Severity,
    Status,
    can_transition,
    clone_incident,
    parse_severity,
    parse_status,
)
from .metrics import Metrics
from .store import (
    AlreadyExistsError,
    IncidentResolvedError,
    IncidentStore,
    InvalidTransitionError,
    MemoryStore,
    NotFoundError,
)

MAX_BODY_BYTES = 8 * 1024
MAX_ID_ATTEMPTS = 5
DEFAULT_INITIAL_MESSAGE = "Incident opened."
_STATIC_DIR = Path(__file__).with_name("static")
_UI_CSP = "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'"
SERVICE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,31}$")


class JsonFormatter(logging.Formatter):
    """Structured JSON lines for operational logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, separators=(",", ":"))


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "atlas_incident"):
        named = logging.getLogger(name)
        named.handlers.clear()
        named.addHandler(handler)
        named.setLevel(logging.INFO)
        named.propagate = False


class ApiError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class CreateServiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = None
    name: str | None = None
    description: str | None = None


class CreateIncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: str | None = None
    title: str | None = None
    severity: str | None = None
    message: str | None = None


class AddIncidentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = None
    message: str | None = None


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def default_id_generator() -> str:
    return "inc_" + secrets.token_hex(8)


def _has_control(value: str) -> bool:
    return any(unicodedata.category(char) == "Cc" for char in value)


def _require_text(raw: str | None, field: str, minimum: int, maximum: int) -> str:
    value = (raw or "").strip()
    if len(value) < minimum or len(value) > maximum:
        raise ApiError(422, f"{field} must be {minimum}-{maximum} characters")
    if _has_control(value):
        raise ApiError(422, f"{field} must not contain control characters")
    return value


def _optional_text(raw: str | None, field: str, maximum: int) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    if len(value) > maximum:
        raise ApiError(422, f"{field} must be at most {maximum} characters")
    if _has_control(value):
        raise ApiError(422, f"{field} must not contain control characters")
    return value


def _message_text(raw: str | None) -> str:
    value = (raw or "").strip()
    if not value:
        raise ApiError(422, "message is required")
    if len(value) > 2000:
        raise ApiError(422, "message must be at most 2000 characters")
    for char in value:
        if unicodedata.category(char) == "Cc" and char not in "\n\r\t":
            raise ApiError(422, "message contains unsupported control characters")
    return value


def _service_id(raw: str | None) -> str:
    value = (raw or "").strip()
    if not SERVICE_ID_PATTERN.fullmatch(value):
        raise ApiError(422, "id must be 2-32 characters, start with a lowercase letter, and contain only lowercase letters, digits, or hyphens")
    return value


def _service_json(service: Service) -> dict[str, Any]:
    payload: dict[str, Any] = {"id": service.id, "name": service.name, "created_at": iso_time(service.created_at)}
    if service.description:
        payload["description"] = service.description
    return payload


def _incident_json(record: Incident) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": record.id,
        "service_id": record.service_id,
        "title": record.title,
        "severity": record.severity.value,
        "status": record.status.value,
        "created_at": iso_time(record.created_at),
        "updated_at": iso_time(record.updated_at),
        "updates": [
            {"status": update.status.value, "message": update.message, "created_at": iso_time(update.created_at)}
            for update in record.updates
        ],
    }
    if record.resolved_at is not None:
        payload["resolved_at"] = iso_time(record.resolved_at)
    return payload


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


async def _decode_json(request: Request, model: type[BaseModel]) -> Any:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise ApiError(415, "Content-Type must be application/json")
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise ApiError(413, "request body is too large")
    if not body.strip():
        raise ApiError(400, "request body must contain a JSON object")
    try:
        data = json.loads(body, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        raise ApiError(400, "invalid JSON request body") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "request body must contain one JSON object")
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        if any(error["type"] == "extra_forbidden" for error in exc.errors()):
            raise ApiError(400, "invalid JSON request body") from exc
        raise ApiError(422, "invalid request fields") from exc


def create_app(
    *,
    version: str | None = None,
    store: IncidentStore | None = None,
    metrics: Metrics | None = None,
    now: Any = None,
    id_generator: Any = None,
    logger: logging.Logger | None = None,
    auth: AuthSettings | None = None,
) -> FastAPI:
    version = version if version is not None else os.getenv("ATLAS_VERSION", "dev")
    store = store or MemoryStore()
    metrics = metrics or Metrics()
    now = now or utc_now
    id_generator = id_generator or default_id_generator
    logger = logger or logging.getLogger("atlas_incident.api")
    draining = threading.Event()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        logger.info("server_started", extra={"fields": {"service": "atlas-incident-api", "version": version}})
        yield
        close = getattr(store, "close", None)
        if callable(close):
            try:
                close()
            except Exception as exc:
                logger.warning("store_close_failed", extra={"fields": {"error_type": type(exc).__name__}})
        logger.info("server_stopped", extra={"fields": {"service": "atlas-incident-api", "version": version}})

    app = FastAPI(title="Atlas Incident API", version=version, docs_url="/docs", redoc_url=None, lifespan=lifespan)
    app.state.store = store
    app.state.metrics = metrics
    app.state.draining = draining
    app.state.version = version
    app.state.auth_configured = auth is not None

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse({"error": exc.message}, status_code=exc.status_code)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            message = "route not found"
        elif exc.status_code == 405:
            message = "method not allowed"
        else:
            message = str(exc.detail)
        return JSONResponse({"error": message}, status_code=exc.status_code)

    @app.middleware("http")
    async def observability(request: Request, call_next: Any) -> Response:
        request_id = secrets.token_hex(8)
        started = time.perf_counter()
        public_probe = request.url.path in ("/healthz", "/readyz")
        if auth is not None and not public_probe and not verify_basic_authorization(request.headers.get("authorization"), auth):
            response: Response = Response(
                content='{"error":"authentication required"}',
                status_code=401,
                media_type="application/json",
                headers={"WWW-Authenticate": 'Basic realm="Atlas Incident Console", charset="UTF-8"'},
            )
        else:
            try:
                response = await call_next(request)
            except Exception:
                logger.exception("unhandled_exception", extra={"fields": {"request_id": request_id}})
                response = JSONResponse({"error": "internal server error"}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/ui"):
            response.headers["Content-Security-Policy"] = _UI_CSP
            response.headers["Cache-Control"] = "no-store"
        if request.url.path != "/metrics":
            route = getattr(request.scope.get("route"), "path", None) or "unmatched"
            metrics.observe(route, request.method, response.status_code)
            logger.info(
                "http_request",
                extra={
                    "fields": {
                        "request_id": request_id,
                        "route": route,
                        "method": request.method,
                        "path": request.url.path,
                        "status": response.status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                    }
                },
            )
        return response

    @app.get("/")
    async def service_info() -> dict[str, str]:
        return {"service": "atlas-incident-api", "version": version, "status": "ok"}

    @app.get("/ui", include_in_schema=False)
    async def operator_console() -> Response:
        return Response(content=(_STATIC_DIR / "index.html").read_text(encoding="utf-8"), media_type="text/html; charset=utf-8")

    @app.get("/ui/app.js", include_in_schema=False)
    async def operator_console_script() -> Response:
        return Response(content=(_STATIC_DIR / "app.js").read_text(encoding="utf-8"), media_type="text/javascript; charset=utf-8")

    @app.get("/ui/style.css", include_in_schema=False)
    async def operator_console_style() -> Response:
        return Response(content=(_STATIC_DIR / "style.css").read_text(encoding="utf-8"), media_type="text/css; charset=utf-8")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def ready() -> Response:
        if draining.is_set():
            return JSONResponse({"status": "draining"}, status_code=503)
        try:
            await run_in_threadpool(store.ping)
        except Exception as exc:
            logger.warning("readiness_dependency_failed", extra={"fields": {"error": str(exc)}})
            return JSONResponse({"status": "not_ready"}, status_code=503)
        return JSONResponse({"status": "ready"}, status_code=200)

    @app.get("/metrics")
    async def prometheus_metrics() -> Response:
        return Response(content=metrics.render(version), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.get("/api/v1/admin/session")
    async def admin_session() -> dict[str, bool]:
        return {"authenticated": True}

    @app.post("/api/v1/services", status_code=201)
    async def create_service(request: Request) -> Response:
        body = await _decode_json(request, CreateServiceRequest)
        sid = _service_id(body.id)
        name = _require_text(body.name, "name", 2, 80)
        description = _optional_text(body.description, "description", 280)
        record = Service(id=sid, name=name, description=description, created_at=now())
        try:
            await run_in_threadpool(store.create_service, record)
        except AlreadyExistsError as exc:
            raise ApiError(409, "service already exists") from exc
        except Exception as exc:
            logger.exception("service_create_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not register service") from exc
        return JSONResponse(_service_json(record), status_code=201, headers={"Location": f"/api/v1/services/{sid}"})

    @app.get("/api/v1/services")
    async def list_services() -> dict[str, Any]:
        try:
            records = await run_in_threadpool(store.list_services)
            services = [_service_json(item) for item in records]
        except Exception as exc:
            logger.exception("services_list_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not list services") from exc
        return {"services": services, "count": len(services)}

    @app.get("/api/v1/services/{service_id}")
    async def get_service(service_id: str) -> dict[str, Any]:
        try:
            record = await run_in_threadpool(store.get_service, service_id)
            return _service_json(record)
        except NotFoundError as exc:
            raise ApiError(404, "service not found") from exc
        except Exception as exc:
            logger.exception("service_get_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not retrieve service") from exc

    @app.post("/api/v1/incidents", status_code=201)
    async def create_incident(request: Request) -> Response:
        body = await _decode_json(request, CreateIncidentRequest)
        sid = _service_id(body.service_id)
        title = _require_text(body.title, "title", 3, 120)
        try:
            severity = parse_severity(body.severity or "")
        except ValueError as exc:
            raise ApiError(422, str(exc)) from exc
        message = _message_text(body.message) if (body.message or "").strip() else DEFAULT_INITIAL_MESSAGE
        try:
            await run_in_threadpool(store.get_service, sid)
        except NotFoundError as exc:
            raise ApiError(422, "service_id does not reference a registered service") from exc
        except Exception as exc:
            logger.exception("incident_service_lookup_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not verify service") from exc

        opened_at = now()
        record: Incident | None = None
        for _ in range(MAX_ID_ATTEMPTS):
            try:
                generated = id_generator()
                if inspect.isawaitable(generated):
                    generated = await generated
            except Exception as exc:
                logger.exception("incident_id_generation_failed", extra={"fields": {"error": str(exc)}})
                raise ApiError(500, "could not allocate incident identifier") from exc
            if not isinstance(generated, str) or not generated.strip():
                continue
            candidate = Incident(
                id=generated,
                service_id=sid,
                title=title,
                severity=severity,
                status=Status.INVESTIGATING,
                created_at=opened_at,
                updated_at=opened_at,
                updates=[IncidentUpdate(status=Status.INVESTIGATING, message=message, created_at=opened_at)],
            )
            try:
                await run_in_threadpool(store.create_incident, candidate)
                record = candidate
                break
            except AlreadyExistsError:
                continue
            except Exception as exc:
                logger.exception("incident_create_failed", extra={"fields": {"error": str(exc)}})
                raise ApiError(500, "could not create incident") from exc
        if record is None:
            logger.error("incident_id_attempts_exhausted", extra={"fields": {"attempts": MAX_ID_ATTEMPTS}})
            raise ApiError(500, "could not allocate incident identifier")
        metrics.record_incident_opened()
        return JSONResponse(_incident_json(record), status_code=201, headers={"Location": f"/api/v1/incidents/{record.id}"})

    @app.get("/api/v1/incidents")
    async def list_incidents(request: Request) -> dict[str, Any]:
        for key in request.query_params.keys():
            if key not in ("status", "service_id"):
                raise ApiError(400, "unsupported query parameter: " + key)
        raw_status = request.query_params.get("status", "").strip().lower()
        open_only = raw_status == "open"
        wanted_status: Status | None = None
        if raw_status and not open_only:
            try:
                wanted_status = parse_status(raw_status)
            except ValueError as exc:
                raise ApiError(422, "status filter must be open, investigating, identified, monitoring, or resolved") from exc
        service_filter = request.query_params.get("service_id", "").strip()
        if service_filter:
            try:
                service_filter = _service_id(service_filter)
            except ApiError as exc:
                raise ApiError(422, "service_id filter must be 2-32 characters, start with a lowercase letter, and contain only lowercase letters, digits, or hyphens") from exc
        try:
            records = await run_in_threadpool(store.list_incidents)
        except Exception as exc:
            logger.exception("incidents_list_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not list incidents") from exc
        filtered: list[dict[str, Any]] = []
        for record in records:
            if service_filter and record.service_id != service_filter:
                continue
            if raw_status:
                if open_only and record.status is Status.RESOLVED:
                    continue
                if not open_only and record.status is not wanted_status:
                    continue
            filtered.append(_incident_json(record))
        return {"incidents": filtered, "count": len(filtered)}

    @app.get("/api/v1/incidents/{incident_id}")
    async def get_incident(incident_id: str) -> dict[str, Any]:
        try:
            record = await run_in_threadpool(store.get_incident, incident_id)
            return _incident_json(record)
        except NotFoundError as exc:
            raise ApiError(404, "incident not found") from exc
        except Exception as exc:
            logger.exception("incident_get_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not retrieve incident") from exc

    @app.post("/api/v1/incidents/{incident_id}/updates")
    async def add_incident_update(incident_id: str, request: Request) -> dict[str, Any]:
        body = await _decode_json(request, AddIncidentUpdateRequest)
        try:
            status = parse_status(body.status or "")
        except ValueError as exc:
            raise ApiError(422, str(exc)) from exc
        message = _message_text(body.message)
        update = IncidentUpdate(status=status, message=message, created_at=now())
        try:
            updated = await run_in_threadpool(store.add_incident_update, incident_id, update)
        except NotFoundError as exc:
            raise ApiError(404, "incident not found") from exc
        except IncidentResolvedError as exc:
            raise ApiError(409, "incident is resolved and cannot be updated") from exc
        except InvalidTransitionError as exc:
            raise ApiError(409, "invalid incident status transition") from exc
        except Exception as exc:
            logger.exception("incident_update_failed", extra={"fields": {"error": str(exc)}})
            raise ApiError(500, "could not add incident update") from exc
        metrics.record_incident_update(status is Status.RESOLVED)
        return _incident_json(updated)

    return app


app = create_app()

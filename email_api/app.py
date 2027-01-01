"""HTTP API: authenticate, bound and validate JSON, submit once, report result."""
import hmac
import json
import logging
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .config import Config, unique_object
from .message import (AttachmentLimitExceeded, InvalidMessage, RecipientDenied,
                      Submission, build_message, resolve_recipient)
from .smtp_client import submit

logger = logging.getLogger("uvicorn.error")
bearer = HTTPBearer(auto_error=False)
REQUEST_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["recipient", "subject", "body"],
    "properties": {
        "recipient": {"type": "string", "maxLength": 254},
        "subject": {"type": "string", "minLength": 1},
        "body": {"type": "string", "minLength": 1},
        "attachments": {
            "type": "array", "description": "Optional in-memory binary attachments.",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["filename", "content_base64"],
                "properties": {
                    "filename": {"type": "string", "minLength": 1, "maxLength": 255},
                    "content_type": {"type": "string", "default": "application/octet-stream"},
                    "content_base64": {"type": "string", "contentEncoding": "base64",
                                       "description": "Standard padded Base64-encoded file bytes."},
                },
            },
        },
    },
}


def create_app(config: Config) -> FastAPI:
    app = FastAPI(title="Email Submission API", version="0.2.0",
                  docs_url=None, redoc_url=None)

    def response(http_status: int, code: str, request_id: str, status: str = "rejected",
                 headers: dict | None = None) -> JSONResponse:
        # No user-provided strings, SMTP responses, recipients or secrets in logs.
        logger.info("email_request id=%s status=%s code=%s", request_id, status, code)
        return JSONResponse({"status": status, "code": code, "request_id": request_id},
                            status_code=http_status, headers=headers)

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.post(
        "/v1/messages",
        operation_id="send_email",
        summary="Submit one plain-text email with optional attachments to an authorized recipient",
        openapi_extra={
            "requestBody": {"required": True, "content": {
                "application/json": {"schema": REQUEST_SCHEMA}
            }},
            # Include the anonymous alternative when authentication is disabled.
            **({"security": [{}]} if config.api_token is None else {}),
        },
        responses={200: {"description": "SMTP server accepted the message", "content": {
                       "application/json": {"schema": {"type": "object", "required": ["status", "code", "request_id"],
                           "properties": {"status": {"type": "string", "enum": ["accepted"]},
                                          "code": {"type": "string"}, "request_id": {"type": "string", "format": "uuid"}}}}}},
                   400: {"description": "Invalid JSON"},
                   401: {"description": "Authentication required"},
                   403: {"description": "Recipient denied"},
                   413: {"description": "Request or attachment limit exceeded"},
                   415: {"description": "Unsupported media type"},
                   422: {"description": "Invalid message"},
                   500: {"description": "Internal failure or uncertain outcome"},
                   502: {"description": "SMTP failure or uncertain outcome"},
                   504: {"description": "SMTP timeout"}},
    )
    async def send_email(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> JSONResponse:
        request_id = str(uuid4())
        if config.api_token is not None and (
            credentials is None or len(request.headers.getlist("authorization")) != 1
            or not hmac.compare_digest(credentials.credentials.encode("utf-8"), config.api_token.encode("ascii"))
        ):
            return response(401, "unauthorized", request_id, headers={"WWW-Authenticate": "Bearer"})
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return response(415, "unsupported_media_type", request_id)
        length = request.headers.get("content-length")
        if length is not None:
            if not length.isascii() or not length.isdecimal() or len(length) > 12:
                return response(400, "invalid_content_length", request_id)
            if int(length) > config.max_request_bytes:
                return response(413, "request_too_large", request_id)
        payload = bytearray()
        try:
            async for chunk in request.stream():
                if len(payload) + len(chunk) > config.max_request_bytes:
                    return response(413, "request_too_large", request_id)
                payload.extend(chunk)
            data = await run_in_threadpool(lambda: json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object))
            del payload
        except (ValueError, UnicodeError, RecursionError, ClientDisconnect):
            return response(400, "invalid_json", request_id)
        try:
            submission = await run_in_threadpool(Submission.from_json, data, config)
            del data
            recipient = resolve_recipient(config, submission.recipient)
        except AttachmentLimitExceeded:
            return response(413, "attachment_limit_exceeded", request_id)
        except InvalidMessage:
            return response(422, "invalid_message", request_id)
        except RecipientDenied:
            return response(403, "recipient_denied", request_id)
        try:
            message = await run_in_threadpool(build_message, config, submission, recipient, request_id)
        except Exception:
            # Unexpected failures must not expose message content or configured secrets.
            return response(500, "internal_error", request_id, "failed")
        try:
            outcome = await run_in_threadpool(submit, config, message, recipient)
        except Exception:
            # Cannot prove whether an unexpected transport failure preceded DATA.
            return response(500, "smtp_outcome_uncertain", request_id, "uncertain")
        return response(outcome.http_status, outcome.code, request_id, outcome.status)

    return app


def app_from_env() -> FastAPI:
    config = Config.from_env()
    if config.api_token is None:
        logger.warning("API authentication is disabled (no API token configured)")
    return create_app(config)

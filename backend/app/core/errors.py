from uuid import uuid4

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def safe_error_response(
    request_id: str,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "request_id": request_id,
            "error": {
                "code": code,
                "message": message,
            },
        },
        headers=headers,
    )


def request_identifier(request: Request) -> str:
    return getattr(request.state, "request_id", str(uuid4()))


async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
):
    return safe_error_response(
        request_identifier(request),
        422,
        "VALIDATION_ERROR",
        "One or more request parameters are invalid.",
    )


async def http_error_handler(
    request: Request,
    exc: HTTPException,
):
    messages = {
        400: ("BAD_REQUEST", "Invalid request."),
        404: ("NOT_FOUND", "Resource not found."),
        405: ("METHOD_NOT_ALLOWED", "Method not allowed."),
        429: ("RATE_LIMITED", "Request rate limit exceeded."),
        503: ("SERVICE_UNAVAILABLE", "Service temporarily unavailable."),
    }

    code, message = messages.get(
        exc.status_code,
        ("HTTP_ERROR", "The request could not be completed."),
    )

    headers = {}

    if exc.headers:
        if exc.status_code == 429:
            retry_after = exc.headers.get("Retry-After", "")

            if retry_after.isascii() and retry_after.isdigit():
                headers["Retry-After"] = retry_after

        if exc.status_code == 405:
            allow = exc.headers.get("Allow")

            if allow:
                headers["Allow"] = allow

    return safe_error_response(
        request_identifier(request),
        exc.status_code,
        code,
        message,
        headers=headers,
    )

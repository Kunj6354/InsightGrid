import json
import logging
from time import perf_counter
from uuid import uuid4

from app.core.errors import safe_error_response


logger = logging.getLogger("insightgrid.requests")


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id

        start = perf_counter()
        status_code = 500
        response_started = False
        error_code = None

        async def send_with_context(message):
            nonlocal status_code, response_started

            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]

                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != b"x-request-id"
                ]

                headers.append(
                    (b"x-request-id", request_id.encode("ascii"))
                )

                message = {**message, "headers": headers}

            await send(message)

        try:
            await self.app(scope, receive, send_with_context)

        except Exception:
            error_code = "INTERNAL_ERROR"

            if response_started:
                raise

            response = safe_error_response(
                request_id,
                500,
                "INTERNAL_ERROR",
                "An unexpected error occurred.",
            )

            await response(scope, receive, send_with_context)

        finally:
            route = scope.get("route")

            record = {
                "request_id": request_id,
                "method": scope.get("method"),
                "route": getattr(route, "path", "unmatched"),
                "status": status_code,
                "latency_ms": round(
                    (perf_counter() - start) * 1000, 2
                ),
                "error_code": error_code,
            }

            logger.info(json.dumps(record, separators=(",", ":")))

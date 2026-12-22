import json
import logging
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


SENSITIVE_VALUE = "test-sensitive-value-never-disclose"


class FakeRedis:
    async def ping(self):
        return True

    async def aclose(self):
        pass


def build_application():
    app = create_app(
        Settings(_env_file=None),
        lambda _: FakeRedis(),
    )

    # These diagnostic routes exist only in the test application.
    @app.get("/test-validation")
    async def validation(value: int):
        return {"value": value}

    @app.get("/test-failure")
    async def failure():
        raise RuntimeError(SENSITIVE_VALUE)

    @app.get("/test-http-error")
    async def http_error():
        raise HTTPException(
            status_code=400,
            detail=SENSITIVE_VALUE,
        )

    @app.get("/test-rate-limit")
    async def rate_limit():
        raise HTTPException(
            status_code=429,
            detail=SENSITIVE_VALUE,
            headers={"Retry-After": "10"},
        )

    return app


def test_request_id_generated():
    with TestClient(build_application()) as client:
        response = client.get("/health/live")

        assert response.status_code == 200
        UUID(response.headers["x-request-id"])


def test_request_ids_are_unique():
    with TestClient(build_application()) as client:
        first = client.get("/health/live")
        second = client.get("/health/live")

        assert first.headers["x-request-id"] != (
            second.headers["x-request-id"]
        )


def test_untrusted_request_id_not_reflected():
    with TestClient(build_application()) as client:
        response = client.get(
            "/health/live",
            headers={"X-Request-ID": SENSITIVE_VALUE},
        )

        request_id = response.headers["x-request-id"]

        assert request_id != SENSITIVE_VALUE
        UUID(request_id)


def test_validation_error_sanitized():
    with TestClient(build_application()) as client:
        response = client.get(
            "/test-validation",
            params={"value": SENSITIVE_VALUE},
        )

        assert response.status_code == 422
        assert SENSITIVE_VALUE not in response.text
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unexpected_error_sanitized():
    with TestClient(build_application()) as client:
        response = client.get("/test-failure")

        assert response.status_code == 500
        assert SENSITIVE_VALUE not in response.text
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_http_error_detail_not_exposed():
    with TestClient(build_application()) as client:
        response = client.get("/test-http-error")

        assert response.status_code == 400
        assert SENSITIVE_VALUE not in response.text


def test_error_request_id_matches_header():
    with TestClient(build_application()) as client:
        response = client.get("/test-failure")

        assert response.json()["request_id"] == (
            response.headers["x-request-id"]
        )


def test_rate_limit_preserves_retry_after():
    with TestClient(build_application()) as client:
        response = client.get("/test-rate-limit")

        assert response.status_code == 429
        assert response.headers["retry-after"] == "10"
        assert SENSITIVE_VALUE not in response.text


def test_unknown_route_is_sanitized():
    with TestClient(build_application()) as client:
        response = client.get("/" + SENSITIVE_VALUE)

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
        assert SENSITIVE_VALUE not in response.text


def test_logs_exclude_query_and_authorization(caplog):
    caplog.set_level(logging.INFO, logger="insightgrid.requests")

    with TestClient(build_application()) as client:
        client.get(
            "/health/live",
            params={"q": SENSITIVE_VALUE},
            headers={"Authorization": "Bearer " + SENSITIVE_VALUE},
        )

    records = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "insightgrid.requests"
    ]

    assert len(records) == 1

    record = records[0]

    assert record["route"] == "/health/live"
    assert record["status"] == 200
    assert record["latency_ms"] >= 0
    assert SENSITIVE_VALUE not in json.dumps(record)


def test_unknown_route_logs_no_raw_path(caplog):
    caplog.set_level(logging.INFO, logger="insightgrid.requests")

    with TestClient(build_application()) as client:
        client.get("/" + SENSITIVE_VALUE)

    records = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "insightgrid.requests"
    ]

    assert records[0]["route"] == "unmatched"
    assert SENSITIVE_VALUE not in json.dumps(records)


def test_internal_error_log_is_safe(caplog):
    caplog.set_level(logging.INFO, logger="insightgrid.requests")

    with TestClient(build_application()) as client:
        client.get("/test-failure")

    records = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "insightgrid.requests"
    ]

    assert records[0]["status"] == 500
    assert records[0]["error_code"] == "INTERNAL_ERROR"
    assert SENSITIVE_VALUE not in json.dumps(records)


def test_request_id_cors_exposure():
    with TestClient(build_application()) as client:
        response = client.get(
            "/health/live",
            headers={"Origin": "http://127.0.0.1:5178"},
        )

        assert "x-request-id" in response.headers[
            "access-control-expose-headers"
        ].lower()


def test_health_endpoints_preserved():
    with TestClient(build_application()) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200

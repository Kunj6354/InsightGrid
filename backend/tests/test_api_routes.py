import pytest

from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


class IsolatedRedis:
    async def ping(self):
        raise AssertionError("Data routes must not contact Redis yet")

    async def aclose(self):
        pass


@pytest.fixture
def client():
    app = create_app(
        Settings(_env_file=None),
        lambda _: IsolatedRedis(),
    )

    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    "route,params,provider",
    [
        (
            "/location/search",
            {"q": "Vadodara"},
            "nominatim",
        ),
        (
            "/weather",
            {"lat": 22.3, "lon": 73.2},
            "open-meteo",
        ),
        (
            "/currency",
            [("base", "INR"), ("quotes", "USD"), ("quotes", "EUR")],
            "frankfurter",
        ),
        (
            "/currency/history",
            [
                ("base", "INR"),
                ("quotes", "USD"),
                ("from", "2025-01-01"),
                ("to", "2025-01-31"),
            ],
            "frankfurter",
        ),
        (
            "/research",
            {"q": "machine learning"},
            "openalex",
        ),
        (
            "/github/trending",
            {"limit": 10},
            "github",
        ),
    ],
)
def test_valid_routes_report_honest_unavailability(
    client, route, params, provider,
):
    response = client.get("/api/v1" + route, params=params)

    assert response.status_code == 503

    result = response.json()

    assert result["status"] == "unavailable"
    assert result["data"] is None
    assert result["meta"]["fetched_at"] is None
    assert result["meta"]["source_time"] is None
    assert provider in result["meta"]["sources"]
    assert result["error"]["code"] == "DATA_SERVICE_NOT_READY"


@pytest.mark.parametrize(
    "route,params",
    [
        ("/location/search", {}),
        ("/location/search", {"q": " "}),
        ("/location/search", {"q": "Vadodara", "country_code": "IND"}),
        ("/weather", {"lat": 22.3}),
        ("/weather", {"lat": 91, "lon": 73}),
        ("/weather", {"lat": "NaN", "lon": 73}),
        ("/currency", {"base": "INVALID"}),
        ("/currency", {"base": "INR", "quotes": "INR"}),
        ("/currency/history", {"from": "2025-01-01"}),
        (
            "/currency/history",
            {"from": "2025-02-01", "to": "2025-01-01"},
        ),
        ("/research", {"q": ""}),
        ("/research", {"q": "robotics", "limit": 21}),
        ("/github/trending", {"limit": 0}),
        ("/dashboard", {"lat": 22.3}),
        (
            "/dashboard",
            {"city": "Vadodara", "lat": 22.3, "lon": 73.2},
        ),
        ("/dashboard", {"unexpected": "not-allowed"}),
    ],
)
def test_invalid_requests_rejected(client, route, params):
    response = client.get("/api/v1" + route, params=params)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_dashboard_reports_all_modules(client):
    response = client.get("/api/v1/dashboard")

    assert response.status_code == 503

    result = response.json()

    assert result["request_id"] == response.headers["x-request-id"]
    assert result["generated_at"]

    for module in (
        "location",
        "weather",
        "currency",
        "research",
        "github",
    ):
        assert result[module]["status"] == "unavailable"
        assert result[module]["data"] is None


def test_dashboard_coordinate_mode(client):
    response = client.get(
        "/api/v1/dashboard",
        params={"lat": 22.3, "lon": 73.2},
    )

    assert response.status_code == 503


def test_sensitive_invalid_input_is_not_reflected(client):
    value = "sensitive-value-" + "x" * 121

    response = client.get(
        "/api/v1/location/search",
        params={"q": value},
    )

    assert response.status_code == 422
    assert value not in response.text


def test_openapi_has_all_versioned_routes(client):
    schema = client.get("/openapi.json").json()

    expected = {
        "/api/v1/location/search",
        "/api/v1/weather",
        "/api/v1/currency",
        "/api/v1/currency/history",
        "/api/v1/research",
        "/api/v1/github/trending",
        "/api/v1/dashboard",
    }

    actual = {
        path
        for path in schema["paths"]
        if path.startswith("/api/v1/")
    }

    assert actual == expected

    for path in expected:
        operation = schema["paths"][path]["get"]

        assert "200" in operation["responses"]
        assert "422" in operation["responses"]
        assert "503" in operation["responses"]

        assert request_schema_exists(operation, "200")
        assert request_schema_exists(operation, "503")


def request_schema_exists(operation, status):
    return bool(
        operation["responses"][status]
        ["content"]["application/json"]["schema"]
    )


def test_history_query_aliases_in_openapi(client):
    schema = client.get("/openapi.json").json()

    parameters = schema["paths"][
        "/api/v1/currency/history"
    ]["get"]["parameters"]

    names = {parameter["name"] for parameter in parameters}

    assert {"base", "quotes", "from", "to"} <= names


def test_unsupported_http_method(client):
    response = client.post("/api/v1/dashboard")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_no_data_routes_outside_versioned_namespace(client):
    response = client.get("/dashboard")

    assert response.status_code == 404


def test_liveness_remains_independent(client):
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}

import pytest

from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError

from app.config.settings import Settings
from app.main import create_app


class FakeRedis:
    def __init__(self, available=True, error=False):
        self.available = available
        self.error = error
        self.closed = False
        self.ping_count = 0

    async def ping(self):
        self.ping_count += 1

        if self.error:
            raise ConnectionError("internal dependency details")

        return self.available

    async def aclose(self):
        self.closed = True


def make_settings(**kwargs):
    return Settings(_env_file=None, **kwargs)


def test_default_configuration():
    settings = make_settings()

    assert settings.app_port == 8088
    assert settings.max_outbound_concurrency == 6
    assert settings.dashboard_deadline_seconds == 2.5


@pytest.mark.parametrize("port", [0, 65536])
def test_invalid_ports(port):
    with pytest.raises(ValidationError):
        make_settings(app_port=port)


@pytest.mark.parametrize("concurrency", [0, 7])
def test_invalid_concurrency(concurrency):
    with pytest.raises(ValidationError):
        make_settings(max_outbound_concurrency=concurrency)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "file:///tmp/test",
        "http://localhost/path",
        "http://user:password@localhost",
    ],
)
def test_invalid_cors_origin(origin):
    with pytest.raises(ValidationError):
        make_settings(cors_origins=[origin])


def test_invalid_deadline_relationship():
    with pytest.raises(ValidationError):
        make_settings(
            request_deadline_seconds=1,
            dashboard_deadline_seconds=2.5,
        )


def test_provider_secret_repr_is_redacted():
    settings = make_settings(github_token="test-placeholder-secret")

    assert "test-placeholder-secret" not in repr(settings)


def test_liveness_does_not_ping_redis():
    redis = FakeRedis(error=True)
    app = create_app(make_settings(), lambda _: redis)

    with TestClient(app) as client:
        response = client.get("/health/live")

        assert response.status_code == 200
        assert response.json() == {"status": "alive"}
        assert redis.ping_count == 0


def test_readiness_when_redis_available():
    redis = FakeRedis()
    app = create_app(make_settings(), lambda _: redis)

    with TestClient(app) as client:
        response = client.get("/health/ready")

        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
        assert redis.ping_count == 1


@pytest.mark.parametrize("error", [False, True])
def test_readiness_when_redis_unavailable(error):
    redis = FakeRedis(available=False, error=error)
    app = create_app(make_settings(), lambda _: redis)

    with TestClient(app) as client:
        response = client.get("/health/ready")

        assert response.status_code == 503
        assert response.json() == {"status": "not_ready"}
        assert "internal dependency details" not in response.text


def test_application_resources_closed():
    redis = FakeRedis()
    app = create_app(make_settings(), lambda _: redis)

    with TestClient(app):
        http_client = app.state.http_client
        assert not http_client.is_closed
        assert not redis.closed

    assert redis.closed
    assert http_client.is_closed


def test_health_openapi_contract():
    app = create_app(make_settings(), lambda _: FakeRedis())

    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()

        assert "/health/live" in schema["paths"]
        assert "/health/ready" in schema["paths"]
        assert "503" in schema["paths"]["/health/ready"]["get"]["responses"]


def test_cors_denies_unapproved_origin():
    app = create_app(make_settings(), lambda _: FakeRedis())

    with TestClient(app) as client:
        response = client.get(
            "/health/live",
            headers={"Origin": "https://unapproved.example"},
        )

        assert "access-control-allow-origin" not in response.headers


def test_cors_allows_configured_origin():
    app = create_app(make_settings(), lambda _: FakeRedis())

    with TestClient(app) as client:
        response = client.get(
            "/health/live",
            headers={"Origin": "http://127.0.0.1:5178"},
        )

        assert response.headers["access-control-allow-origin"] == (
            "http://127.0.0.1:5178"
        )

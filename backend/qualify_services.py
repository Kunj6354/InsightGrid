"""Run from backend with Docker Desktop and the IG-V1-05 Redis image."""
import asyncio
import socket
import subprocess
import uuid
from time import perf_counter

import httpx
import uvicorn

from app.main import create_app
from tests.provider_fixtures import Providers, configuration, Op


IMAGE = "sha256:71da9275c5f3fcb97d0fa0c8c5b36cc995327265420f17a04bfd544f458059f7"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def inventory():
    return (set(docker("ps", "-aq").split()), set(docker("network", "ls", "-q").split()))


async def exercise(api, providers, container):
    assert (await api.get("/health/ready")).status_code == 200
    modules = ("location", "weather", "currency", "research", "github")

    async def dashboard():
        start = perf_counter()
        response = await api.get("/api/v1/dashboard")
        elapsed = (perf_counter() - start) * 1000
        assert response.status_code == 200
        data = response.json()
        for name in modules:
            assert data[name]["status"] == "fresh", (name, data[name]["error"])
        return elapsed

    times = []
    for _ in range(25):
        times.extend(await asyncio.gather(*(dashboard() for _ in range(4))))
    assert sum(providers.calls.values()) == 6 and max(providers.calls.values()) == 1
    print("HTTP 100/100, complete 100/100, modules 500/500, six fixture calls")
    for label, sample in [("cold", times[:4]), ("warm", times[4:])]:
        ordered = sorted(sample)
        print(label, "p50/p95 ms", round(ordered[len(sample)//2-1], 2),
              round(ordered[(95*len(sample)-1)//100], 2))
    for route in ("location/search?q=Vadodara", "weather?lat=22.3&lon=73.2",
                  "currency", "currency/history?from=2025-01-01&to=2025-01-10",
                  "research?q=machine%20learning", "github/trending"):
        response = await api.get("/api/v1/" + route)
        assert response.status_code == 200 and response.json()["status"] == "fresh", route
    providers.fail[Op.WEATHER] = 503
    partial = await api.get("/api/v1/dashboard?lat=1&lon=2")
    assert partial.status_code == 200
    assert partial.json()["weather"]["status"] == "unavailable"
    assert partial.json()["currency"]["status"] == "fresh"
    before = providers.calls.copy()
    await asyncio.to_thread(docker, "stop", container)
    assert (await api.get("/health/live")).status_code == 200
    assert (await api.get("/health/ready")).status_code == 503
    assert (await api.get("/api/v1/dashboard")).status_code == 503
    assert providers.calls == before
    print("Standalone routes, partial dashboard and Redis outage PASS")


async def serve(container):
    port = int(docker("port", container, "6379/tcp").split(":")[-1])
    providers = Providers()
    app = create_app(
        configuration(redis_url=f"redis://127.0.0.1:{port}/0", client_requests_per_minute=120),
        http_transport=httpx.MockTransport(providers),
    )
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    await asyncio.sleep(0.02)
            async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=10) as api:
                await exercise(api, providers, container)
        finally:
            server.should_exit = True
            await task


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    before = inventory()
    name = "ig06-" + uuid.uuid4().hex
    network = docker("network", "create", name)
    try:
        container = docker("create", "--pull=never", "--name", name, "--network", name,
                           "-p", "127.0.0.1::6379", "--tmpfs", "/data", IMAGE,
                           "redis-server", "--appendonly", "no")
        try:
            docker("start", container)
            asyncio.run(serve(container))
        finally:
            docker("rm", "-f", "-v", container)
    finally:
        docker("network", "rm", network)
        assert before == inventory()
        print("Container and network inventory preserved")


if __name__ == "__main__":
    main()

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

async_api = pytest.importorskip("playwright.async_api")

REPO_ROOT = Path(__file__).resolve().parents[2]
API_KEY = "test-key"


@pytest.fixture
def server(tmp_path):
    """The real app on a free local port with an empty data directory."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log_path = tmp_path / "server.log"
    with log_path.open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=REPO_ROOT,
            env={**os.environ, "SN_DATA_DIR": str(tmp_path / "data")},
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    httpx.get(f"{url}/api/health").raise_for_status()
                    break
                except httpx.HTTPError:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        pytest.fail(f"Server did not start:\n{log_path.read_text()}")
                    time.sleep(0.1)
            httpx.put(f"{url}/api/settings/api_key", json={"value": API_KEY}).raise_for_status()
            yield url
        finally:
            proc.terminate()
            proc.wait(timeout=10)


@pytest.fixture
def api(server):
    with httpx.Client(base_url=server, headers={"X-API-Key": API_KEY}) as client:
        yield client


@pytest.fixture
async def page(server):
    """An unlocked browser page. The test loads the app itself with page.goto('/')."""
    async with async_api.async_playwright() as p:
        if not Path(p.chromium.executable_path).exists():
            pytest.skip("Chromium not installed: run `playwright install chromium`")
        browser = await p.chromium.launch()
        context = await browser.new_context(
            base_url=server, viewport={"width": 1280, "height": 600}, service_workers="block"
        )
        await context.add_init_script(f"localStorage.setItem('sn_apiKey', '\"{API_KEY}\"')")
        yield await context.new_page()
        await browser.close()

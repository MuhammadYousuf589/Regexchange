"""``serve --public`` hosting mode (D-091): exact public host, https Origin, env handling."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from regex_change import cli, web
from regex_change.web import bind_socket, check_public_hosts, create_app

PUBLIC = "regexchange.onrender.com"


def test_public_host_and_https_origin_accepted() -> None:
    app = create_app(10000, [PUBLIC])
    with TestClient(app, base_url=f"https://{PUBLIC}") as client:
        assert client.get("/").status_code == 200
        response = client.post(
            "/api/compare",
            json={"old": "ab*", "new": "ab+"},
            headers={"Origin": f"https://{PUBLIC}", "Sec-Fetch-Site": "same-origin"},
        )
        assert response.status_code == 200
        assert response.json()["status"] != "ERROR"


@pytest.mark.parametrize(
    ("base", "origin"),
    [
        ("https://evil.example.com", None),  # other Host still rejected
        (f"https://{PUBLIC}.evil.com", None),  # suffix trick
        (f"https://{PUBLIC}", f"http://{PUBLIC}"),  # plain-http Origin rejected
        (f"https://{PUBLIC}", "https://evil.example.com"),  # cross-site Origin rejected
    ],
)
def test_public_mode_still_rejects_others(base: str, origin: str | None) -> None:
    headers = {"Origin": origin} if origin else {}
    with TestClient(create_app(10000, [PUBLIC]), base_url=base) as client:
        response = client.post("/api/compare", json={"old": "a", "new": "a"}, headers=headers)
        assert response.status_code in (400, 403)


def test_local_default_does_not_accept_public_host() -> None:
    with TestClient(create_app(10000), base_url=f"https://{PUBLIC}") as client:
        assert client.get("/").status_code == 400


@pytest.mark.parametrize(
    "bad",
    ["", "localhost", "*.onrender.com", "a.com:80", "https://a.com", "a..com", "-a.com", "á.com"],
)
def test_check_public_hosts_rejects(bad: str) -> None:
    with pytest.raises(ValueError, match="invalid public host"):
        check_public_hosts([bad])


def test_check_public_hosts_normalizes() -> None:
    assert check_public_hosts([" App.OnRender.com ", "app.onrender.com"]) == ("app.onrender.com",)


def test_bind_socket_rejects_other_hosts() -> None:
    with pytest.raises(ValueError, match="host"):
        bind_socket(10000, "192.168.1.5")


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("REGEX_CHANGE_PUBLIC_HOSTS", "RENDER_EXTERNAL_HOSTNAME", "PORT"):
        monkeypatch.delenv(name, raising=False)


def test_public_without_host_is_usage_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear(monkeypatch)
    assert cli.main(["serve", "--public"]) == cli.EXIT_INVALID
    assert "REGEX_CHANGE_PUBLIC_HOSTS" in capsys.readouterr().err


def test_public_bad_port_env_is_usage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", PUBLIC)
    monkeypatch.setenv("PORT", "abc")
    assert cli.main(["serve", "--public"]) == cli.EXIT_INVALID


def test_public_reads_render_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", PUBLIC)
    monkeypatch.setenv("PORT", "10000")
    seen: dict[str, Any] = {}

    class FakeSock:
        def close(self) -> None:
            pass

    def fake_bind(port: int, host: str = web.HOST) -> FakeSock:
        seen["bind"] = (host, port)
        return FakeSock()

    def fake_run(sock: Any, port: int, hosts: Any = ()) -> None:
        seen["run"] = (port, tuple(hosts))

    monkeypatch.setattr(web, "bind_socket", fake_bind)
    monkeypatch.setattr(web, "run_server", fake_run)
    assert cli.main(["serve", "--public"]) == cli.EXIT_OK
    assert seen["bind"] == (web.PUBLIC_BIND_HOST, 10000)
    assert seen["run"] == (10000, (PUBLIC,))


def test_local_serve_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("PORT", "10000")  # ignored without --public
    seen: dict[str, Any] = {}

    class FakeSock:
        def close(self) -> None:
            pass

    def fake_bind(port: int, host: str = web.HOST) -> FakeSock:
        seen["bind"] = (host, port)
        return FakeSock()

    monkeypatch.setattr(web, "bind_socket", fake_bind)
    monkeypatch.setattr(web, "run_server", lambda sock, port: None)
    assert cli.main(["serve"]) == cli.EXIT_OK
    assert seen["bind"] == (web.HOST, cli.DEFAULT_PORT)

"""Stage 83 — server-side API key and one-time WebSocket ticket."""

from __future__ import annotations

import os
import sys
import time
import unittest
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from fastapi.testclient import TestClient  # noqa: E402

import api_auth  # noqa: E402
import deye_gateway  # noqa: E402
from domain.models import DataSource  # noqa: E402
from domain.telemetry import TelemetrySnapshot, utc_now_iso  # noqa: E402
from services.telemetry_hub import hub  # noqa: E402


class TestApiKey(unittest.TestCase):
    def test_auth_disabled_by_default_is_reported_honestly(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(api_auth.API_KEY_ENV, None)
            with TestClient(deye_gateway.app) as client:
                health = client.get("/api/health").json()
                response = client.get("/api/telemetry/full")
        self.assertEqual(health["auth_enabled"], False)
        self.assertNotIn("secret", str(health).lower())
        self.assertEqual(response.status_code, 200)

    def test_rest_requires_valid_api_key(self):
        with patch.dict(os.environ, {api_auth.API_KEY_ENV: "test-secret"}):
            with TestClient(deye_gateway.app) as client:
                missing = client.get("/api/telemetry/full")
                wrong = client.get("/api/telemetry/full", headers={"X-API-Key": "bad"})
                correct = client.get("/api/telemetry/full", headers={"X-API-Key": "test-secret"})
                quality = client.get("/api/telemetry/quality", headers={"X-API-Key": "test-secret"})
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(correct.status_code, 200)
        self.assertEqual(quality.status_code, 200)
        self.assertNotIn("test-secret", missing.text)
        self.assertNotIn("test-secret", wrong.text)
        for body in (correct.json(), quality.json()):
            self.assertNotIn("test-secret", str(body))

    def test_health_does_not_expose_secrets_or_telemetry(self):
        with patch.dict(os.environ, {api_auth.API_KEY_ENV: "test-secret"}):
            with TestClient(deye_gateway.app) as client:
                health = client.get("/api/health").json()
        self.assertEqual(health["auth_enabled"], True)
        self.assertEqual(health["api_key_env"], "SUNLINK_API_KEY")
        self.assertNotIn("test-secret", str(health))
        self.assertNotIn("categories", health)


class TestWsTicket(unittest.TestCase):
    def test_ticket_requires_api_key_and_is_single_use(self):
        with patch.dict(os.environ, {api_auth.API_KEY_ENV: "test-secret"}):
            with TestClient(deye_gateway.app) as client:
                self.assertEqual(client.post("/api/auth/ws-ticket").status_code, 401)
                response = client.post(
                    "/api/auth/ws-ticket", headers={"X-API-Key": "test-secret"}
                )
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(data["auth_enabled"], True)
                self.assertEqual(data["expires_in"], 30)
                self.assertTrue(data["subprotocol"].startswith(api_auth.WS_TICKET_PREFIX))
                self.assertTrue(api_auth.consume_ws_ticket(data["subprotocol"]))
                self.assertFalse(api_auth.consume_ws_ticket(data["subprotocol"]))
                self.assertNotIn("test-secret", str(data))

    def test_expired_ticket_is_rejected(self):
        with patch.dict(os.environ, {api_auth.API_KEY_ENV: "test-secret"}):
            with TestClient(deye_gateway.app) as client:
                ticket = client.post(
                    "/api/auth/ws-ticket", headers={"X-API-Key": "test-secret"}
                ).json()["subprotocol"]
            token = ticket[len(api_auth.WS_TICKET_PREFIX):]
            api_auth._tickets[token] = time.monotonic() - 1
            self.assertFalse(api_auth.consume_ws_ticket(ticket))

    def test_websocket_rejects_missing_ticket_and_accepts_valid_one(self):
        with patch.dict(os.environ, {api_auth.API_KEY_ENV: "test-secret"}):
            with TestClient(deye_gateway.app) as client:
                with self.assertRaises(Exception):
                    with client.websocket_connect("/ws"):
                        pass
                ticket = client.post(
                    "/api/auth/ws-ticket", headers={"X-API-Key": "test-secret"}
                ).json()["subprotocol"]
                hub.publish(TelemetrySnapshot(
                    inverter_id="test", source=DataSource.DEMO_SIMULATOR,
                    timestamp=utc_now_iso(), connection_ok=True, values={},
                ))
                with client.websocket_connect(
                    "/ws", headers={"sec-websocket-protocol": ticket}
                ) as ws:
                    frame = ws.receive_json()
        self.assertEqual(frame["type"], "live_data")
        self.assertNotIn("test-secret", str(frame))
        self.assertNotIn(ticket, str(frame))


if __name__ == "__main__":
    unittest.main()


class TestCorsAllowlist(unittest.TestCase):
    """Stage 84: explicit CORS allowlist, never wildcard with credentials."""

    def _preflight(self, origin: str) -> "object":
        # CORS middleware reads the allowlist once at app construction.
        import importlib
        app = importlib.reload(deye_gateway).app
        with TestClient(app) as client:
            return client.options(
                "/api/telemetry/full",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "X-API-Key",
                },
            )

    def test_parse_rejects_wildcard_and_garbage(self):
        self.assertEqual(api_auth.parse_cors_origins(None), [])
        self.assertEqual(api_auth.parse_cors_origins(""), [])
        self.assertEqual(api_auth.parse_cors_origins("  ,  "), [])
        self.assertEqual(api_auth.parse_cors_origins("*"), [])
        self.assertEqual(api_auth.parse_cors_origins("*, https://a.example"), ["https://a.example"])
        self.assertEqual(api_auth.parse_cors_origins("ftp://x, javascript:alert(1), notaurl"), [])
        self.assertEqual(
            api_auth.parse_cors_origins("https://a.example/, https://a.example, http://192.168.1.5:4173"),
            ["https://a.example", "http://192.168.1.5:4173"],
        )
        self.assertEqual(api_auth.parse_cors_origins("https://user:pw@host"), [])

    def test_allowed_origin_is_echoed_and_unknown_is_not(self):
        with patch.dict(os.environ, {api_auth.CORS_ORIGINS_ENV: "https://web.example"}):
            allowed = self._preflight("https://web.example")
            denied = self._preflight("https://evil.example")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers.get("access-control-allow-origin"), "https://web.example")
        self.assertEqual(allowed.headers.get("access-control-allow-credentials"), "true")
        self.assertIn("X-API-Key", allowed.headers.get("access-control-allow-headers", ""))
        self.assertNotEqual(denied.headers.get("access-control-allow-origin"), "https://evil.example")
        self.assertNotEqual(denied.headers.get("access-control-allow-origin"), "*")

    def test_empty_config_allows_no_origin(self):
        with patch.dict(os.environ, {api_auth.CORS_ORIGINS_ENV: ""}):
            response = self._preflight("https://web.example")
        self.assertIsNone(response.headers.get("access-control-allow-origin"))

    def test_health_reports_cors_without_origins(self):
        import importlib
        with patch.dict(os.environ, {api_auth.CORS_ORIGINS_ENV: "https://web.example"}):
            app = importlib.reload(deye_gateway).app
            with TestClient(app) as client:
                health = client.get("/api/health").json()
        self.assertEqual(health["cors_origins_count"], 1)
        self.assertEqual(health["cors_env"], "SUNLINK_CORS_ORIGINS")
        self.assertNotIn("web.example", str(health))

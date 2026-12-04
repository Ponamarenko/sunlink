"""Stage 86: same-origin Web UI served by the backend at /app."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from fastapi.testclient import TestClient  # noqa: E402

import deye_gateway  # noqa: E402


def _make_dist(root: Path) -> Path:
    dist = root / "dist"
    (dist / "src").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><link rel="stylesheet" href="./styles.css">'
        '<script type="module" src="./src/main.js"></script>',
        encoding="utf-8",
    )
    (dist / "styles.css").write_text("body{margin:0}", encoding="utf-8")
    (dist / "src" / "main.js").write_text("console.log('ok')", encoding="utf-8")
    (dist / ".hidden").write_text("secret", encoding="utf-8")
    return dist


class TestWebAppServing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dist = _make_dist(Path(self._tmp.name))
        self._env = patch.dict(os.environ, {deye_gateway.WEB_DIST_ENV: str(self.dist)})
        self._env.start()
        os.environ.pop("SUNLINK_API_KEY", None)
        self.client = TestClient(deye_gateway.app)

    def tearDown(self):
        self.client.close()
        self._env.stop()
        self._tmp.cleanup()

    def test_app_without_trailing_slash_redirects_to_app_slash(self):
        response = self.client.get("/app", follow_redirects=False)
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response.headers["location"], "/app/")

    def test_app_slash_serves_index_html(self):
        response = self.client.get("/app/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/html"))
        self.assertIn("./styles.css", response.text)
        self.assertIn("./src/main.js", response.text)
        self.assertEqual(response.headers.get("x-content-type-options"), "nosniff")

    def test_assets_are_served_with_relative_layout(self):
        css = self.client.get("/app/styles.css")
        js = self.client.get("/app/src/main.js")
        self.assertEqual(css.status_code, 200)
        self.assertTrue(css.headers["content-type"].startswith("text/css"))
        self.assertEqual(js.status_code, 200)
        self.assertTrue(js.headers["content-type"].startswith("text/javascript"))

    def test_missing_asset_is_404_not_html(self):
        response = self.client.get("/app/src/missing.js")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(response.headers["content-type"].startswith("application/json"))
        self.assertEqual(response.json(), {"detail": "Not Found"})

    def test_extensionless_path_falls_back_to_index_for_spa(self):
        response = self.client.get("/app/settings")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/html"))

    def test_traversal_and_hidden_files_are_rejected(self):
        for path in (
            "/app/../deye_gateway.py",
            "/app/..%2Fdeye_gateway.py",
            "/app/.hidden",
            "/app/src/../.hidden",
            "/app/%2e%2e/config.yaml",
        ):
            response = self.client.get(path)
            self.assertIn(response.status_code, (404, 400), path)
            self.assertNotIn("secret", response.text)
            self.assertNotIn("SUNLINK_", response.text)

    def test_unknown_api_path_stays_json_404(self):
        for method, path in (("GET", "/api/does-not-exist"), ("POST", "/api/nope/deeper")):
            response = self.client.request(method, path)
            self.assertEqual(response.status_code, 404)
            self.assertTrue(response.headers["content-type"].startswith("application/json"))
            self.assertNotIn("<!doctype", response.text.lower())

    def test_api_routes_are_not_shadowed_by_web_app(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/version").status_code, 200)
        self.assertEqual(self.client.get("/api/telemetry/full").status_code, 200)
        self.assertEqual(self.client.get("/").json()["version"], "2.0.0")

    def test_missing_dist_returns_json_503(self):
        with patch.dict(os.environ, {deye_gateway.WEB_DIST_ENV: str(Path(self._tmp.name) / "nope")}):
            response = self.client.get("/app/")
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.headers["content-type"].startswith("application/json"))
        self.assertNotIn(str(self._tmp.name), response.text)

    def test_default_dist_is_backend_web_dist(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(deye_gateway.WEB_DIST_ENV, None)
            expected = Path(deye_gateway.__file__).resolve().parent / "web" / "dist"
            self.assertEqual(deye_gateway.web_dist_dir(), expected)

    def test_cors_is_unchanged_by_web_app(self):
        response = self.client.get("/api/health", headers={"Origin": "https://evil.example"})
        self.assertNotEqual(response.headers.get("access-control-allow-origin"), "*")
        self.assertIsNone(response.headers.get("access-control-allow-origin"))
        health = response.json()
        self.assertEqual(health["auth_enabled"], False)
        self.assertEqual(health["cors_origins_count"], 0)


if __name__ == "__main__":
    unittest.main()

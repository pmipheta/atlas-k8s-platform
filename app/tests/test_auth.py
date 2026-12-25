import base64
import unittest

from fastapi.testclient import TestClient

from atlas_incident.api import create_app
from atlas_incident.auth import AuthSettings, verify_basic_authorization

PASSWORD = "AtlasTestOnlyUiPassword-WithEntropy!2026"
USER = "atlas-operator"


def header(username: str = USER, password: str = PASSWORD) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


class AuthHelperTests(unittest.TestCase):
    def test_valid_credentials_and_repr_redaction(self):
        settings = AuthSettings(USER, PASSWORD)
        self.assertTrue(verify_basic_authorization(header(), settings))
        self.assertNotIn(PASSWORD, repr(settings))

    def test_invalid_schemes_malformed_and_wrong_credentials(self):
        settings = AuthSettings(USER, PASSWORD)
        for value in (None, "", "Bearer " + PASSWORD, "Basic !!!", "Basic " + base64.b64encode(b"nocolon").decode(), header(password="wrong-password-123456")):
            self.assertFalse(verify_basic_authorization(value, settings), value)

    def test_configuration_rejects_weak_or_whitespace_secrets(self):
        for username, password in (("", PASSWORD), ("has space", PASSWORD), ("atlas:operator", PASSWORD), (USER, "too-short"), (USER, "with space " * 3)):
            with self.assertRaises(ValueError):
                AuthSettings(username, password)


class AuthenticatedConsoleTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(version="0.7.0-test", auth=AuthSettings(USER, PASSWORD)))

    def tearDown(self):
        self.client.close()

    def test_probes_stay_public_but_ui_api_and_metrics_require_auth(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        for path in ("/ui", "/api/v1/services", "/api/v1/admin/session", "/metrics"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401, path)
            self.assertEqual(response.headers["www-authenticate"], 'Basic realm="Atlas Incident Console", charset="UTF-8"')
        self.assertEqual(self.client.get("/ui", headers={"Authorization": header(password="wrong-password-123456")}).status_code, 401)

    def test_console_assets_authenticated_with_strict_csp_and_no_inline_unsafe(self):
        response = self.client.get("/ui", headers={"Authorization": header()})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Atlas Incident Console", response.text)
        self.assertIn('src="/ui/app.js"', response.text)
        csp = response.headers["content-security-policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        script = self.client.get("/ui/app.js", headers={"Authorization": header()})
        self.assertEqual(script.status_code, 200)
        self.assertNotIn("innerHTML", script.text)
        self.assertIn("textContent", script.text)
        style = self.client.get("/ui/style.css", headers={"Authorization": header()})
        self.assertEqual(style.status_code, 200)
        self.assertIn("prefers-reduced-motion", style.text)
        self.assertIn(":focus-visible", style.text)
        self.assertIn("Fira Sans", style.text)
        self.assertIn("Fira Code", style.text)
        self.assertNotIn("https://", style.text)
        self.assertIn('name="color-scheme" content="light"', response.text)
        self.assertIn("--bg: #F8FAFC", style.text)
        self.assertIn('class="skip-link"', response.text)
        self.assertIn("aria-live=\"polite\"", response.text)
        self.assertIn("Read-only demo", response.text)
        self.assertIn("admin-dialog", response.text)
        self.assertIn("/api/v1/admin/session", script.text)
        self.assertIn("sessionStorage", script.text)
        self.assertIn("renderAccess", script.text)
        self.assertIn("<dialog", response.text)
        self.assertIn("<caption", response.text)
        self.assertIn("aria-describedby", response.text)
        self.assertNotIn("https://", response.text)
        for behavior in ("showSummary", "aria-invalid", "addEventListener", "textContent"):
            self.assertIn(behavior, script.text)

    def test_authenticated_api_lifecycle_works_and_remains_private(self):
        headers = {"Authorization": header()}
        created = self.client.post("/api/v1/services", json={"id": "payments", "name": "Payments API"}, headers=headers)
        self.assertEqual(created.status_code, 201)
        incident = self.client.post("/api/v1/incidents", json={"service_id": "payments", "title": "Checkout failures", "severity": "sev2"}, headers=headers)
        self.assertEqual(incident.status_code, 201)
        identifier = incident.json()["id"]
        updated = self.client.post(f"/api/v1/incidents/{identifier}/updates", json={"status": "identified", "message": "Queue saturated"}, headers=headers)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["status"], "identified")
        listed = self.client.get("/api/v1/incidents", headers=headers)
        self.assertEqual(listed.json()["count"], 1)


if __name__ == "__main__":
    unittest.main()

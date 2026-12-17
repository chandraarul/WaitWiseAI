"""
WaitWise AI – CORS middleware tests
=====================================
Verifies that CORSMiddleware is correctly configured on the FastAPI app.

Tests cover:
  - Allowed origin receives Access-Control-Allow-Origin header.
  - Allowed origin preflight (OPTIONS) returns the correct CORS headers.
  - A disallowed origin does NOT receive Access-Control-Allow-Origin.
  - Multiple comma-separated origins can be configured.
  - Required HTTP methods (GET, POST, OPTIONS) are advertised.
  - Required headers (Content-Type, Accept) are advertised.
  - allow_credentials is not True.

Isolation strategy
------------------
CORS_ALLOWED_ORIGINS is read by main.py at module import time, so
testing a custom value requires a fresh Python process.  Two test
classes (TestMultipleOrigins, TestCustomOriginSubprocess) spawn a
subprocess that imports main with the desired env-var and prints JSON
results.  All other classes use the already-imported module so they
do NOT reload or evict 'main' from sys.modules — this preserves the
module identity that other test files depend on for @patch() to work.

Run with:
    .venv\\Scripts\\python.exe -m pytest test_api_cors.py -v
"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient
from main import app, CORS_ALLOWED_ORIGINS  # import once; never reload

# Default allowed origin set in main.py when CORS_ALLOWED_ORIGINS is unset.
_DEFAULT_ORIGIN = "http://localhost:5173"

# Shared client using the already-imported app — no reload, no sys.modules surgery.
_client = TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# SUBPROCESS HELPER
# ---------------------------------------------------------------------------

_PROBE_SCRIPT = """\
import os, sys, json
sys.path.insert(0, r'{backend_dir}')
os.environ['CORS_ALLOWED_ORIGINS'] = {origins!r}

import importlib
# Remove any cached main so the env-var is picked up.
for k in list(sys.modules):
    if k == 'main':
        del sys.modules[k]
import main
from fastapi.testclient import TestClient

client = TestClient(main.app, raise_server_exceptions=False)
origin = {origin!r}
resp = client.get('/health', headers={{'Origin': origin}})
result = {{
    'status_code': resp.status_code,
    'allow_origin': resp.headers.get('access-control-allow-origin', ''),
    'module_origins': main.CORS_ALLOWED_ORIGINS,
}}
print(json.dumps(result))
"""

_PROBE_SCRIPT_PREFLIGHT = """\
import os, sys, json
sys.path.insert(0, r'{backend_dir}')
os.environ['CORS_ALLOWED_ORIGINS'] = {origins!r}

for k in list(sys.modules):
    if k == 'main':
        del sys.modules[k]
import main
from fastapi.testclient import TestClient

client = TestClient(main.app, raise_server_exceptions=False)
origin = {origin!r}
resp = client.options('/health', headers={{
    'Origin': origin,
    'Access-Control-Request-Method': 'POST',
    'Access-Control-Request-Headers': 'Content-Type',
}})
result = {{
    'status_code': resp.status_code,
    'allow_origin': resp.headers.get('access-control-allow-origin', ''),
    'allow_methods': resp.headers.get('access-control-allow-methods', ''),
    'allow_headers': resp.headers.get('access-control-allow-headers', ''),
}}
print(json.dumps(result))
"""

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_PYTHON      = sys.executable


def _run_probe(origins: str, origin: str, preflight: bool = False) -> dict:
    """
    Run a fresh Python subprocess that loads main with *origins* set as
    CORS_ALLOWED_ORIGINS and returns the CORS response headers as a dict.
    The subprocess isolation ensures sys.modules in the test process is
    never touched.
    """
    template = _PROBE_SCRIPT_PREFLIGHT if preflight else _PROBE_SCRIPT
    script = template.format(
        backend_dir=_BACKEND_DIR,
        origins=origins,
        origin=origin,
    )
    result = subprocess.run(
        [_PYTHON, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Probe subprocess failed:\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}"
        )
    return json.loads(result.stdout.strip())


# ---------------------------------------------------------------------------
# TEST 1 — Default / allowed origin  (in-process, no reload)
# ---------------------------------------------------------------------------

class TestAllowedOrigin(unittest.TestCase):
    """
    Uses the already-imported app.  CORS_ALLOWED_ORIGINS defaults to
    http://localhost:5173 when the env-var is absent.
    """

    origin = _DEFAULT_ORIGIN

    def test_get_health_returns_200(self):
        resp = _client.get("/health", headers={"Origin": self.origin})
        self.assertEqual(resp.status_code, 200)

    def test_allowed_origin_header_present(self):
        resp = _client.get("/health", headers={"Origin": self.origin})
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_allowed_origin_header_value(self):
        resp = _client.get("/health", headers={"Origin": self.origin})
        self.assertEqual(
            resp.headers["access-control-allow-origin"],
            self.origin,
        )

    def test_no_origin_header_still_200(self):
        """Requests without an Origin header must still work (non-browser)."""
        resp = _client.get("/health")
        self.assertEqual(resp.status_code, 200)

    def test_cors_allowed_origins_contains_default(self):
        """CORS_ALLOWED_ORIGINS module-level list must contain the default."""
        self.assertIn(self.origin, CORS_ALLOWED_ORIGINS)


# ---------------------------------------------------------------------------
# TEST 2 — Preflight (OPTIONS) request  (in-process, no reload)
# ---------------------------------------------------------------------------

class TestPreflightRequest(unittest.TestCase):
    """OPTIONS preflight from an allowed origin returns required CORS headers."""

    origin = _DEFAULT_ORIGIN

    @classmethod
    def setUpClass(cls):
        cls.preflight_headers = {
            "Origin":                         cls.origin,
            "Access-Control-Request-Method":  "POST",
            "Access-Control-Request-Headers": "Content-Type",
        }

    def test_preflight_returns_200(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        self.assertEqual(resp.status_code, 200)

    def test_preflight_allow_origin_present(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_preflight_allow_origin_value(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        self.assertEqual(
            resp.headers["access-control-allow-origin"],
            self.origin,
        )

    def test_preflight_allow_methods_present(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        self.assertIn("access-control-allow-methods", resp.headers)

    def test_preflight_get_method_allowed(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        methods = resp.headers.get("access-control-allow-methods", "")
        self.assertIn("GET", methods)

    def test_preflight_post_method_allowed(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        methods = resp.headers.get("access-control-allow-methods", "")
        self.assertIn("POST", methods)

    def test_preflight_allow_headers_present(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        self.assertIn("access-control-allow-headers", resp.headers)

    def test_preflight_content_type_header_allowed(self):
        resp = _client.options("/health", headers=self.preflight_headers)
        headers = resp.headers.get("access-control-allow-headers", "").lower()
        self.assertIn("content-type", headers)


# ---------------------------------------------------------------------------
# TEST 3 — Disallowed origin  (in-process, no reload)
# ---------------------------------------------------------------------------

class TestDisallowedOrigin(unittest.TestCase):
    """Requests from a disallowed origin must not receive CORS headers."""

    bad_origin = "http://evil.example.com"

    def test_disallowed_origin_no_allow_origin_header(self):
        resp = _client.get("/health", headers={"Origin": self.bad_origin})
        allow = resp.headers.get("access-control-allow-origin", "")
        self.assertNotEqual(allow, self.bad_origin)

    def test_disallowed_origin_response_still_200(self):
        """The endpoint itself still responds; only the CORS header is absent."""
        resp = _client.get("/health", headers={"Origin": self.bad_origin})
        self.assertEqual(resp.status_code, 200)

    def test_disallowed_preflight_no_allow_origin(self):
        resp = _client.options("/health", headers={
            "Origin":                        self.bad_origin,
            "Access-Control-Request-Method": "GET",
        })
        allow = resp.headers.get("access-control-allow-origin", "")
        self.assertNotEqual(allow, self.bad_origin)


# ---------------------------------------------------------------------------
# TEST 4 — Multiple configured origins  (subprocess)
# ---------------------------------------------------------------------------

class TestMultipleOrigins(unittest.TestCase):
    """
    Both origins in a comma-separated CORS_ALLOWED_ORIGINS must be accepted.
    Uses subprocess so the env-var is picked up at import time without
    touching this process's sys.modules.
    """

    ORIGINS_VAR = "http://localhost:5173,https://waitwise.example.com"

    def test_first_origin_allowed(self):
        data = _run_probe(self.ORIGINS_VAR, "http://localhost:5173")
        self.assertEqual(data["allow_origin"], "http://localhost:5173")

    def test_second_origin_allowed(self):
        data = _run_probe(self.ORIGINS_VAR, "https://waitwise.example.com")
        self.assertEqual(data["allow_origin"], "https://waitwise.example.com")

    def test_both_origins_in_module_list(self):
        data = _run_probe(self.ORIGINS_VAR, "http://localhost:5173")
        self.assertIn("http://localhost:5173",        data["module_origins"])
        self.assertIn("https://waitwise.example.com", data["module_origins"])

    def test_unrelated_origin_still_blocked(self):
        data = _run_probe(self.ORIGINS_VAR, "http://other.example.com")
        self.assertNotEqual(data["allow_origin"], "http://other.example.com")


# ---------------------------------------------------------------------------
# TEST 5 — Custom single origin via env-var  (subprocess)
# ---------------------------------------------------------------------------

class TestCustomOriginSubprocess(unittest.TestCase):
    """
    A custom single origin set via CORS_ALLOWED_ORIGINS is respected.
    Verifies that the env-var is actually read at import time.
    """

    CUSTOM_ORIGIN = "https://custom.waitwise.example.com"

    def test_custom_origin_allowed(self):
        data = _run_probe(self.CUSTOM_ORIGIN, self.CUSTOM_ORIGIN)
        self.assertEqual(data["allow_origin"], self.CUSTOM_ORIGIN)

    def test_custom_origin_in_module_list(self):
        data = _run_probe(self.CUSTOM_ORIGIN, self.CUSTOM_ORIGIN)
        self.assertIn(self.CUSTOM_ORIGIN, data["module_origins"])

    def test_default_origin_blocked_when_custom_set(self):
        """http://localhost:5173 must be blocked when only the custom origin is configured."""
        data = _run_probe(self.CUSTOM_ORIGIN, "http://localhost:5173")
        self.assertNotEqual(data["allow_origin"], "http://localhost:5173")

    def test_custom_preflight_returns_200(self):
        data = _run_probe(self.CUSTOM_ORIGIN, self.CUSTOM_ORIGIN, preflight=True)
        self.assertEqual(data["status_code"], 200)

    def test_custom_preflight_allow_methods(self):
        data = _run_probe(self.CUSTOM_ORIGIN, self.CUSTOM_ORIGIN, preflight=True)
        self.assertIn("GET",  data["allow_methods"])
        self.assertIn("POST", data["allow_methods"])

    def test_custom_preflight_allow_headers(self):
        data = _run_probe(self.CUSTOM_ORIGIN, self.CUSTOM_ORIGIN, preflight=True)
        self.assertIn("content-type", data["allow_headers"].lower())


# ---------------------------------------------------------------------------
# TEST 6 — CORS on non-health endpoints  (in-process, no reload)
# ---------------------------------------------------------------------------

class TestCORSOnOtherEndpoints(unittest.TestCase):
    """CORS headers must be present on all API endpoints, not just /health."""

    origin = _DEFAULT_ORIGIN

    def test_stops_search_has_cors_header(self):
        resp = _client.get(
            "/stops/search",
            params={"q": "test"},
            headers={"Origin": self.origin},
        )
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_reports_get_has_cors_header(self):
        resp = _client.get(
            "/reports",
            headers={"Origin": self.origin},
        )
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_preflight_on_reports_post(self):
        resp = _client.options("/reports", headers={
            "Origin":                         self.origin,
            "Access-Control-Request-Method":  "POST",
            "Access-Control-Request-Headers": "Content-Type",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.headers.get("access-control-allow-origin"),
            self.origin,
        )

    def test_preflight_on_decision_evaluate(self):
        resp = _client.options("/decision/evaluate", headers={
            "Origin":                         self.origin,
            "Access-Control-Request-Method":  "POST",
            "Access-Control-Request-Headers": "Content-Type",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access-control-allow-origin", resp.headers)

    def test_preflight_on_journeys_search(self):
        resp = _client.options("/journeys/search", headers={
            "Origin":                         self.origin,
            "Access-Control-Request-Method":  "POST",
            "Access-Control-Request-Headers": "Content-Type",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access-control-allow-origin", resp.headers)


# ---------------------------------------------------------------------------
# TEST 7 — credentials are not allowed  (in-process, no reload)
# ---------------------------------------------------------------------------

class TestCredentialsNotAllowed(unittest.TestCase):
    """
    allow_credentials=False means the browser will not send cookies.
    The header must either be absent or explicitly "false".
    """

    origin = _DEFAULT_ORIGIN

    def test_allow_credentials_not_true(self):
        resp = _client.get("/health", headers={"Origin": self.origin})
        cred_header = resp.headers.get(
            "access-control-allow-credentials", "false"
        ).lower()
        self.assertNotEqual(cred_header, "true")


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)

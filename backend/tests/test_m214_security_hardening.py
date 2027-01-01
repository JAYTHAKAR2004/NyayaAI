"""M2-14 production hardening regression tests: security headers & CORS allowlists."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import _ALLOWED_CORS_HEADERS, _ALLOWED_CORS_METHODS, app, create_app

_VALID_PROD_SECRET = "NyayaAI_M214_Prod_Secret_8f7a6b5c4d3e2f10!"
_VALID_PROD_SIDECAR = {
    "PARSER_BACKEND": "sidecar",
    "PARSER_SIDECAR_URL": "http://parser-sandbox.internal:8090",
    "PARSER_SIDECAR_TOKEN": "NyayaAI_M214_Sidecar_Tok_9f8e7d6c5b4a3210!",
}


def test_security_headers_non_production_api_and_root() -> None:
    with TestClient(app) as client:
        api_res = client.get("/api/v1/health")
        assert api_res.status_code == 200
        assert api_res.headers.get("x-content-type-options") == "nosniff"
        assert api_res.headers.get("x-frame-options") == "DENY"
        assert api_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert (
            api_res.headers.get("permissions-policy")
            == "camera=(), microphone=(), geolocation=()"
        )
        assert api_res.headers.get("cache-control") == "no-store"
        # HSTS must not be forced in non-production HTTP dev/test
        assert "strict-transport-security" not in api_res.headers

        root_res = client.get("/")
        assert root_res.status_code == 200
        assert root_res.headers.get("x-content-type-options") == "nosniff"
        assert root_res.headers.get("x-frame-options") == "DENY"


def test_security_headers_production_enables_hsts_and_cors_allowlist() -> None:
    prod_settings = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        **_VALID_PROD_SIDECAR,
    )
    prod_app = create_app(prod_settings)

    with TestClient(prod_app) as client:
        health_res = client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert (
            health_res.headers.get("strict-transport-security")
            == "max-age=31536000; includeSubDomains"
        )
        assert health_res.headers.get("cache-control") == "no-store"
        assert health_res.headers.get("x-content-type-options") == "nosniff"
        assert health_res.headers.get("x-frame-options") == "DENY"

        # Allowed CORS preflight
        preflight_ok = client.options(
            "/api/v1/retrieval/answer",
            headers={
                "Origin": "https://nyayaai.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type,X-Correlation-ID,Idempotency-Key",
            },
        )
        assert preflight_ok.status_code == 200
        assert preflight_ok.headers.get("access-control-allow-origin") == "https://nyayaai.example"
        assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

        # Disallowed origin gets no allow-origin header
        preflight_bad = client.options(
            "/api/v1/retrieval/answer",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in preflight_bad.headers

    assert "*" not in _ALLOWED_CORS_METHODS
    assert "*" not in _ALLOWED_CORS_HEADERS
    assert "Idempotency-Key" in _ALLOWED_CORS_HEADERS
    assert "X-Correlation-ID" in _ALLOWED_CORS_HEADERS

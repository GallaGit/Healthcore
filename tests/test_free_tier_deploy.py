"""Free-tier / single-container deployment support.

Offline: CORS env parsing, Celery ``rediss://`` handling, opt-in admin/demo
bootstrap against in-memory TinyDB tables, and Qdrant Cloud API-key wiring.
"""

from __future__ import annotations

import os
import ssl
import subprocess
import sys
import textwrap
import types

os.environ.setdefault("SECRET_KEY", "free-tier-deploy-test-secret")

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tinydb import TinyDB  # noqa: E402
from tinydb.storages import MemoryStorage  # noqa: E402

from services.app.core import bootstrap, cors  # noqa: E402
from services.app.domain import user_service  # noqa: E402
from services.app.models.user import UserRole  # noqa: E402
from services.app.tasks import celery_app as celery_module  # noqa: E402

# --------------------------------------------------------------------------- #
# CORS
# --------------------------------------------------------------------------- #


def test_cors_defaults_are_the_local_ui_origins(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert cors.cors_allow_origins() == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]
    monkeypatch.delenv("CORS_ORIGIN_REGEX", raising=False)
    assert cors.cors_allow_origin_regex() is None


def test_cors_origins_env_replaces_defaults_and_is_normalised(monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS",
        " https://healthcore.vercel.app/ , https://app.example.com,,"
        "https://healthcore.vercel.app",
    )
    assert cors.cors_allow_origins() == [
        "https://healthcore.vercel.app",
        "https://app.example.com",
    ]


def test_cors_wildcard_is_ignored(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "*")
    assert cors.cors_allow_origins() == list(cors.DEFAULT_CORS_ORIGINS)
    monkeypatch.setenv("CORS_ORIGINS", "*,https://ok.example.com")
    assert cors.cors_allow_origins() == ["https://ok.example.com"]


def test_cors_invalid_regex_is_ignored(monkeypatch):
    monkeypatch.setenv("CORS_ORIGIN_REGEX", "([unclosed")
    assert cors.cors_allow_origin_regex() is None
    monkeypatch.setenv("CORS_ORIGIN_REGEX", r"https://hc-[a-z0-9-]+\.vercel\.app")
    assert cors.cors_allow_origin_regex() == r"https://hc-[a-z0-9-]+\.vercel\.app"


def test_cors_preflight_with_env_origin_and_regex(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://healthcore.vercel.app")
    monkeypatch.setenv("CORS_ORIGIN_REGEX", r"https://healthcore-[a-z0-9-]+\.vercel\.app")
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors.cors_allow_origins(),
        allow_origin_regex=cors.cors_allow_origin_regex(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/ping")
    def ping():
        return {"ok": True}

    client = TestClient(app)

    def preflight(origin: str):
        return client.options(
            "/ping",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )

    exact = preflight("https://healthcore.vercel.app")
    assert exact.headers["access-control-allow-origin"] == "https://healthcore.vercel.app"
    assert exact.headers["access-control-allow-credentials"] == "true"
    preview = preflight("https://healthcore-git-feat-x-user.vercel.app")
    assert preview.headers["access-control-allow-origin"].startswith("https://healthcore-git")
    # localhost is no longer allowed once CORS_ORIGINS is set.
    assert "access-control-allow-origin" not in preflight("http://localhost:3001").headers
    assert "access-control-allow-origin" not in preflight("https://evil.example.com").headers


def _run_main_cors(env: dict[str, str]) -> str:
    code = textwrap.dedent(
        """
        from fastapi.middleware.cors import CORSMiddleware
        from services.app.main import app
        mw = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
        print(sorted(mw.kwargs["allow_origins"]), mw.kwargs["allow_origin_regex"])
        """
    )
    base = {k: v for k, v in os.environ.items() if not k.startswith("CORS_")}
    base.update({"SECRET_KEY": "x", **env})
    out = subprocess.run(
        [sys.executable, "-c", code],
        env=base,
        capture_output=True,
        text=True,
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    return out.stdout.strip().splitlines()[-1]


def test_main_app_wires_cors_from_env():
    default = _run_main_cors({})
    assert "http://localhost:3001" in default and default.endswith("None")
    custom = _run_main_cors(
        {
            "CORS_ORIGINS": "https://healthcore.vercel.app",
            "CORS_ORIGIN_REGEX": r"https://hc-.*\.vercel\.app",
        }
    )
    assert "https://healthcore.vercel.app" in custom
    assert "localhost" not in custom
    assert r"https://hc-.*\.vercel\.app" in custom


# --------------------------------------------------------------------------- #
# Celery + Upstash (rediss://)
# --------------------------------------------------------------------------- #


def test_plain_redis_url_is_untouched():
    url = "redis://redis:6379/0"
    assert celery_module._celery_redis_url(url) == url


def test_rediss_url_gets_cert_required_by_default():
    url = "rediss://default:pw@eu1-x.upstash.io:6379"
    assert (
        celery_module._celery_redis_url(url)
        == "rediss://default:pw@eu1-x.upstash.io:6379?ssl_cert_reqs=CERT_REQUIRED"
    )
    assert celery_module._celery_redis_url(url + "/0?foo=1").endswith(
        "?foo=1&ssl_cert_reqs=CERT_REQUIRED"
    )


def test_rediss_url_keeps_explicit_ssl_cert_reqs():
    url = "rediss://default:pw@h:6379?ssl_cert_reqs=CERT_NONE"
    assert celery_module._celery_redis_url(url) == url


def test_celery_accepts_rediss_backend_and_broker_validates_certs():
    from celery import Celery

    url = celery_module._celery_redis_url("rediss://default:pw@eu1-x.upstash.io:6379")
    app = Celery("t", broker=url, backend=url)
    # Raised "A rediss:// URL must have parameter ssl_cert_reqs" before the fix.
    assert app.backend.connparams["connection_class"].__name__ == "SSLConnection"
    assert app.backend.connparams["ssl_cert_reqs"] == ssl.CERT_REQUIRED


def test_polling_interval_is_opt_in(monkeypatch):
    monkeypatch.delenv("CELERY_BROKER_POLLING_INTERVAL", raising=False)
    assert celery_module._broker_transport_options() == {"visibility_timeout": 3600}
    monkeypatch.setenv("CELERY_BROKER_POLLING_INTERVAL", "30")
    assert celery_module._broker_transport_options() == {
        "visibility_timeout": 3600,
        "polling_interval": 30.0,
    }
    for bad in ("abc", "0", "-5"):
        monkeypatch.setenv("CELERY_BROKER_POLLING_INTERVAL", bad)
        assert celery_module._broker_transport_options() == {"visibility_timeout": 3600}


# --------------------------------------------------------------------------- #
# Bootstrap admin / demo data
# --------------------------------------------------------------------------- #


@pytest.fixture()
def memory_auth(monkeypatch):
    db = TinyDB(storage=MemoryStorage)
    monkeypatch.setattr(user_service, "users_table", db.table("users"))
    monkeypatch.setattr(user_service, "profiles_table", db.table("profiles"))
    for var in (
        "BOOTSTRAP_ADMIN_EMAIL",
        "BOOTSTRAP_ADMIN_PASSWORD",
        "BOOTSTRAP_ADMIN_NAME",
        "BOOTSTRAP_SEED_DEMO_DATA",
    ):
        monkeypatch.delenv(var, raising=False)
    return db


def test_bootstrap_is_a_noop_without_env(memory_auth):
    assert bootstrap.bootstrap_admin_from_env() is None
    assert user_service.list_users() == []


def test_bootstrap_requires_both_variables_and_a_valid_password(memory_auth, monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@healthcore.example")
    assert bootstrap.bootstrap_admin_from_env() is None
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "short")
    assert bootstrap.bootstrap_admin_from_env() is None
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "long-enough-pass")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "not-an-email")
    assert bootstrap.bootstrap_admin_from_env() is None
    assert user_service.list_users() == []


def test_bootstrap_creates_admin_who_can_log_in(memory_auth, monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@healthcore.example")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "long-enough-pass")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_NAME", "Admin")
    assert bootstrap.bootstrap_admin_from_env() == "created"
    users = user_service.list_users()
    assert [(u.email, u.role, u.is_active) for u in users] == [
        ("admin@healthcore.example", UserRole.ADMIN, True)
    ]
    # Stored hashed and usable with the configured password.
    assert user_service.authenticate_user("admin@healthcore.example", "long-enough-pass")
    stored = user_service.get_user_by_email("admin@healthcore.example")
    assert stored["hashed_password"] != "long-enough-pass"


def test_bootstrap_is_idempotent_and_does_not_reset_the_password(memory_auth, monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@healthcore.example")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "long-enough-pass")
    assert bootstrap.bootstrap_admin_from_env() == "created"
    assert bootstrap.bootstrap_admin_from_env() == "unchanged"
    assert len(user_service.list_users()) == 1
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "another-password-1")
    assert bootstrap.bootstrap_admin_from_env() == "unchanged"
    assert user_service.authenticate_user("admin@healthcore.example", "long-enough-pass")


def test_bootstrap_repromotes_a_demoted_or_disabled_admin(memory_auth, monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@healthcore.example")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "long-enough-pass")
    bootstrap.bootstrap_admin_from_env()
    uid = user_service.list_users()[0].id
    user_service.update_user(
        uid,
        user_service.UserUpdate(role=UserRole.USER, is_active=False),
    )
    assert bootstrap.bootstrap_admin_from_env() == "updated"
    (user,) = user_service.list_users()
    assert user.role is UserRole.ADMIN and user.is_active is True


def test_demo_data_is_opt_in(monkeypatch):
    calls: list[str] = []
    monkeypatch.setitem(
        sys.modules,
        "scripts.seed_incidents",
        types.SimpleNamespace(run_seed=lambda: calls.append("incidents")),
    )
    from services.app.core import seed as seed_module

    monkeypatch.setattr(seed_module, "run_seed", lambda: calls.append("suppliers"))
    monkeypatch.delenv("BOOTSTRAP_SEED_DEMO_DATA", raising=False)
    assert bootstrap.bootstrap_demo_data_from_env() is False
    assert calls == []
    monkeypatch.setenv("BOOTSTRAP_SEED_DEMO_DATA", "true")
    assert bootstrap.bootstrap_demo_data_from_env() is True
    assert calls == ["suppliers", "incidents"]


def test_run_bootstrap_swallows_step_failures(monkeypatch):
    ran: list[str] = []

    def boom():
        raise RuntimeError("disk full")

    def ok():
        ran.append("ok")

    boom.__name__ = "boom"
    monkeypatch.setattr(bootstrap, "bootstrap_admin_from_env", boom)
    monkeypatch.setattr(bootstrap, "bootstrap_demo_data_from_env", ok)
    bootstrap.run_bootstrap_from_env()  # must not raise
    assert ran == ["ok"]


# --------------------------------------------------------------------------- #
# Qdrant Cloud API key
# --------------------------------------------------------------------------- #


def test_rag_settings_read_qdrant_api_key(monkeypatch):
    from data.process.rag import RagSettings

    monkeypatch.delenv("QDRANT_API_KEY", raising=False)
    assert RagSettings.from_env().qdrant_api_key == ""
    monkeypatch.setenv("QDRANT_API_KEY", "  cloud-key  ")
    assert RagSettings.from_env().qdrant_api_key == "cloud-key"


def test_qdrant_client_receives_api_key_only_when_set(monkeypatch):
    import qdrant_client

    from data.process import rag

    seen: list[dict] = []

    class FakeClient:
        def __init__(self, **kwargs):
            seen.append(kwargs)

    monkeypatch.setattr(qdrant_client, "QdrantClient", FakeClient)
    base = dict(
        qdrant_url="https://xyz.cloud.qdrant.io:6333",
        collection="c",
        embedding_api_key="",
        embedding_api_url="",
        embedding_model="",
        embedding_dim=8,
        llm_api_key="",
        llm_api_url="",
        llm_model="",
    )
    rag._get_qdrant_client(rag.RagSettings(**base))
    rag._get_qdrant_client(rag.RagSettings(**base, qdrant_api_key="cloud-key"))
    assert seen[0]["api_key"] is None
    assert seen[1]["api_key"] == "cloud-key"
    assert seen[1]["url"] == "https://xyz.cloud.qdrant.io:6333"


# --------------------------------------------------------------------------- #
# OAUTH_JWT_PRIVATE_KEY_PEM (ephemeral disk: key must come from env)
# --------------------------------------------------------------------------- #


def _fresh_pem() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


@pytest.mark.parametrize("single_line", [False, True])
def test_signing_key_comes_from_env_and_survives_restart(monkeypatch, tmp_path, single_line):
    from services.app.core import oauth_keys

    pem = _fresh_pem()
    monkeypatch.setenv(
        "OAUTH_JWT_PRIVATE_KEY_PEM", pem.strip().replace("\n", "\\n") if single_line else pem
    )
    # No file may be needed or written when the key is injected.
    monkeypatch.setenv("OAUTH_JWT_PRIVATE_KEY_FILE", str(tmp_path / "never-written.pem"))
    oauth_keys._signing_key.cache_clear()
    oauth_keys.get_kid.cache_clear()
    try:
        kid_first = oauth_keys.get_kid()
        # Simulated restart: caches dropped, same env => same key id.
        oauth_keys._signing_key.cache_clear()
        oauth_keys.get_kid.cache_clear()
        assert oauth_keys.get_kid() == kid_first
        assert oauth_keys.get_signing_pem().strip() == pem.strip()
        assert not (tmp_path / "never-written.pem").exists()
    finally:
        monkeypatch.undo()
        oauth_keys._signing_key.cache_clear()
        oauth_keys.get_kid.cache_clear()


# --------------------------------------------------------------------------- #
# Render Blueprint (render.yaml)
# --------------------------------------------------------------------------- #

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _render_service():
    yaml = pytest.importorskip("yaml")
    with open(os.path.join(_ROOT, "render.yaml"), encoding="utf-8") as fh:
        spec = yaml.safe_load(fh)
    (svc,) = spec["services"]
    return svc


def test_render_blueprint_is_one_free_docker_web_service():
    svc = _render_service()
    assert svc["type"] == "web"
    assert svc["runtime"] == "docker"
    assert svc["plan"] == "free"
    assert svc["healthCheckPath"] == "/health"
    assert os.path.isfile(os.path.join(_ROOT, svc["dockerfilePath"]))
    assert svc["dockerContext"] == "."


def test_render_blueprint_fits_512mb_and_has_no_secret_values():
    svc = _render_service()
    env = {e["key"]: e for e in svc["envVars"]}
    assert env["CELERY_POOL"]["value"] == "solo"
    assert env["CELERY_CONCURRENCY"]["value"] == "1"
    assert env["APP_ENV"]["value"] == "production"
    assert "PORT" not in env  # Render injects it
    for key in (
        "SECRET_KEY", "OAUTH_JWT_PRIVATE_KEY_PEM", "AGENT_TOOL_CLIENT_SECRET",
        "MCP_BACKEND_CLIENT_SECRET", "TELEMETRY_INGEST_KEY", "DATABASE_URL",
        "REDIS_URL", "QDRANT_API_KEY", "LLM_API_KEY", "EMBEDDING_API_KEY",
        "RESEND_API_KEY", "BOOTSTRAP_ADMIN_PASSWORD",
    ):
        assert env[key] == {"key": key, "sync": False}, key


def test_entrypoint_runs_a_single_uvicorn_worker_on_port():
    with open(os.path.join(_ROOT, "deploy/single-container/entrypoint.sh"), encoding="utf-8") as fh:
        src = fh.read()
    assert '--port "${PORT}" --workers 1' in src
    assert "flower" not in src.lower().replace("flower is", "")

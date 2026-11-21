"""Fail closed on managed image misconfiguration; Development uses its current path."""
import os
from urllib.parse import urlsplit


def _https_origins(value):
    origins = set()
    for origin in value.split(","):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or "*" in origin
                or parsed.username is not None or parsed.password is not None
                or origin != f"https://{parsed.netloc}"
                or any(ch.isspace() for ch in origin) or "\\" in origin):
            raise ValueError("invalid managed origin")
        _ = parsed.port  # Reject malformed and out-of-range ports as well.
        origins.add(origin)
    return origins


def validate_managed_config(role):
    configured = os.environ.get("LINEAROPT_MANAGED_ROLE")
    if configured is None:
        return
    if configured != role:
        raise RuntimeError("Managed runtime role mismatch")
    if os.environ.get("ALLOW_FAILURE_INJECTION", "false") != "false":
        raise RuntimeError("Managed runtimes require failure injection disabled")
    if role == "worker":
        if os.environ.get("LINEAROPT_EXECUTION_MODE") != "cgroup":
            raise RuntimeError("Managed worker requires delegated job isolation")
        if os.environ.get("CLERK_SECRET_KEY"):
            raise RuntimeError("Managed worker must not receive a Clerk secret")
        return
    if os.environ.get("WORKER_ENABLED") != "false":
        raise RuntimeError("Managed API requires a separate worker")
    if os.environ.get("REQUIRE_ADMIN_MFA") != "true":
        raise RuntimeError("Managed API requires administrator MFA")
    try:
        cors = _https_origins(os.environ.get("CORS_ORIGINS", ""))
        parties = _https_origins(os.environ.get("CLERK_AUTHORIZED_PARTIES", ""))
        public = os.environ.get("PUBLIC_APP_ORIGIN")
        if not parties <= cors or (public and public not in parties):
            raise ValueError("inconsistent managed origins")
    except ValueError:
        raise RuntimeError("Managed API requires explicit matching HTTPS origins") from None

"""Emergent-managed Clerk auth, inert until CLERK_PUBLISHABLE_KEY/CLERK_SECRET_KEY
are set: /api/clerk/config for the frontend, the /api/__clerk production relay
(zero DNS per app), and the require_user dependency for protected routes."""

import base64
import binascii
import os
from functools import lru_cache
from urllib.parse import urlsplit
import ipaddress

import jwt
import requests
from fastapi import APIRouter, HTTPException, Request, Response
from requests.adapters import HTTPAdapter
from starlette.concurrency import run_in_threadpool
from urllib3.util.retry import Retry
import telemetry
from openapi_models import ClerkConfigOut

CLERK_FRONTEND_API = "https://frontend-api.clerk.dev"
CLERK_BACKEND_API = "https://api.clerk.com/v1"
PROXY_PATH = "/api/__clerk"

# Per-hop headers are never relayed; requests decodes the body, so its encoding goes too.
_HOP_HEADERS = {
    "host", "connection", "keep-alive", "content-length", "transfer-encoding",
    "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate",
    "content-encoding", "x-linearopt-client-ip", "x-forwarded-for",
}
_EDGE_CACHE_HEADERS = {"cdn-cache-control", "vercel-cdn-cache-control", "surrogate-control"}

clerk_router = APIRouter(prefix="/api")
_http = requests.Session()
# Clerk's edge closes idle keep-alive connections; retry idempotent calls on a dropped one.
_retry = Retry(total=2, connect=2, read=2, status=0, backoff_factor=0.1,
               allowed_methods=frozenset({"GET", "HEAD", "OPTIONS"}))
_http.mount("https://", HTTPAdapter(pool_maxsize=40, max_retries=_retry))  # matches the threadpool size


def _publishable_key() -> str:
    return os.environ.get("CLERK_PUBLISHABLE_KEY", "")


def _secret_key() -> str:
    return os.environ.get("CLERK_SECRET_KEY", "")


def _expected_issuer() -> str:
    """Bind accepted identities to the configured Clerk instance, not a caller claim."""
    try:
        encoded = _publishable_key().split("_", 2)[2]
        host = base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True).decode().rstrip("$")
        parsed = urlsplit("https://" + host)
        if not host or parsed.hostname != host or parsed.path or parsed.query or parsed.fragment or parsed.port:
            raise ValueError("Invalid instance hostname")
        return "https://" + host
    except (IndexError, ValueError, UnicodeError, binascii.Error):
        raise jwt.InvalidIssuerError("Clerk instance configuration is invalid")


def _is_production() -> bool:
    # Only production instances are served through the /api/__clerk proxy.
    return _publishable_key().startswith("pk_live_")


def configuration_status():
    key, secret = _publishable_key(), _secret_key()
    environment = "live" if key.startswith("pk_live_") else "development"
    prefix = "sk_live_" if environment == "live" else "sk_test_"
    valid = bool(key.startswith(("pk_test_", "pk_live_")) and secret.startswith(prefix) and len(secret) >= 28 and
                 secret.isascii() and all(32 < ord(c) < 127 for c in secret))
    try:
        _expected_issuer()
    except jwt.PyJWTError:
        valid = False
    if environment == "live":
        public = os.environ.get("PUBLIC_APP_ORIGIN", "")
        origin = urlsplit(public)
        valid = valid and origin.scheme == "https" and bool(origin.hostname) and not origin.username and \
            not origin.password and origin.path in ("", "/") and not origin.query and not origin.fragment and \
            public.rstrip("/") in {p.strip().rstrip("/") for p in os.environ.get("CORS_ORIGINS", "").split(",")}
    return {"configured": bool(valid), "environment": environment, "verification": "configuration_only"}


def probe_instance():
    if not configuration_status()["configured"]:
        return False
    try:
        response = _http.get(CLERK_BACKEND_API + "/instance", headers={"Authorization": "Bearer " + _secret_key()}, timeout=10)
        expected = "production" if _is_production() else "development"
        return response.status_code == 200 and response.json().get("environment_type") == expected
    except (requests.RequestException, ValueError):
        return False


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    try:
        trusted = any(ipaddress.ip_address(peer) in ipaddress.ip_network(cidr.strip())
                      for cidr in os.environ.get("TRUSTED_PROXY_CIDRS", "").split(",") if cidr.strip())
        if trusted and request.headers.get("x-linearopt-client-ip"):
            verified = request.headers["x-linearopt-client-ip"].strip()
            return str(ipaddress.ip_address(verified)) if "%" not in verified else ""
        if os.environ.get("LINEAROPT_MANAGED_ROLE") == "api":
            return ""
        return str(ipaddress.ip_address(peer))
    except ValueError:
        return ""


@clerk_router.get("/clerk/config", responses={200: {"model": ClerkConfigOut}})
def clerk_config():
    """What the frontend needs to start Clerk (the publishable key is public)."""
    key = _publishable_key()
    return {
        "enabled": configuration_status()["configured"],
        "publishable_key": key,
        "proxy_url": PROXY_PATH if _is_production() else "",
    }


@clerk_router.api_route("/__clerk/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def clerk_proxy(path: str, request: Request):
    """Relay Clerk's Frontend API through this app's own domain."""
    if not _is_production():
        raise HTTPException(status_code=404)
    if not configuration_status()["configured"]:
        raise HTTPException(503, "Identity provider configuration unavailable")
    client_ip = _client_ip(request)
    if not client_ip:
        raise HTTPException(503, "Verified client IP is unavailable")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_HEADERS}
    headers["Clerk-Proxy-Url"] = os.environ["PUBLIC_APP_ORIGIN"].rstrip("/") + PROXY_PATH
    headers["Clerk-Secret-Key"] = _secret_key()
    headers["X-Forwarded-For"] = client_ip
    headers["Accept-Encoding"] = "gzip"  # requests cannot decode brotli

    try:
        upstream = await run_in_threadpool(
            _http.request,
            request.method,
            f"{CLERK_FRONTEND_API}/{path}",
            params=list(request.query_params.multi_items()),
            headers=headers,
            data=await request.body(),
            allow_redirects=False,
            timeout=30,
        )
    except requests.RequestException:
        # Clerk's frontend retries a 502; an unhandled error would be a bare 500.
        return Response(status_code=502)
    response = Response(content=upstream.content, status_code=upstream.status_code)
    raw = upstream.raw.headers
    for name in {n.lower() for n in raw.keys()} - _HOP_HEADERS - _EDGE_CACHE_HEADERS:
        # getlist keeps every Set-Cookie separate; joining them breaks sessions.
        for value in raw.getlist(name):
            response.raw_headers.append((name.encode(), value.encode()))
    return response


@lru_cache(maxsize=1)
def _jwks_client(secret_key: str) -> jwt.PyJWKClient:
    # Caches Clerk's signing keys and refetches when it meets a new key id.
    return jwt.PyJWKClient(
        f"{CLERK_BACKEND_API}/jwks",
        # Clerk's edge rejects urllib's default User-Agent (Cloudflare 1010).
        headers={"Authorization": f"Bearer {secret_key}", "User-Agent": "emergent-clerk-auth"},
        lifespan=3600,
        timeout=10,
    )


def verify_session_token(token: str) -> dict:
    """Return the verified claims of a Clerk session token, or raise 401."""
    try:
        key = _jwks_client(_secret_key()).get_signing_key_from_jwt(token).key
        audience = [a.strip() for a in os.environ.get("CLERK_JWT_AUDIENCE", "").split(",") if a.strip()]
        claims = jwt.decode(token, key=key, algorithms=["RS256"], leeway=5,
                            issuer=_expected_issuer(), audience=audience or None,
                            options={"require": ["sub", "exp", "iss"]})
        if not isinstance(claims.get("sub"), str) or not claims["sub"]:
            raise jwt.InvalidTokenError("Missing user identity")
        # Browser-issued sessions carry azp. Backend-issued Clerk sessions may omit it.
        configured_parties = os.environ.get("CLERK_AUTHORIZED_PARTIES", os.environ.get("CORS_ORIGINS", ""))
        parties = {p.strip() for p in configured_parties.split(",") if p.strip()}
        if "azp" in claims and (not isinstance(claims["azp"], str) or claims["azp"] not in parties):
            raise jwt.InvalidTokenError("Unauthorized session party")
        return claims
    except jwt.PyJWKClientConnectionError:
        telemetry.increment("identity_provider_unavailable")
        raise HTTPException(status_code=503, detail="Identity provider temporarily unavailable") from None
    except jwt.PyJWTError:
        telemetry.increment("auth_invalid")
        raise HTTPException(status_code=401, detail="Invalid or expired session")


def require_user(request: Request) -> dict:
    """FastAPI dependency: the signed-in user from `Authorization: Bearer`
    (frontend getToken()) or Clerk's `__session` cookie; user["user_id"] is stable."""
    if not _secret_key() or not configuration_status()["configured"]:
        raise HTTPException(status_code=503, detail="Clerk is not configured")
    auth = request.headers.get("authorization", "")
    if auth and not auth.lower().startswith("bearer "):
        telemetry.increment("auth_invalid")
        raise HTTPException(status_code=401, detail="Invalid authorization scheme")
    token = auth[7:] if auth.lower().startswith("bearer ") else request.cookies.get("__session", "")
    if not token:
        telemetry.increment("auth_missing")
        raise HTTPException(status_code=401, detail="Not signed in")
    if not auth and request.method not in {"GET", "HEAD", "OPTIONS"}:
        # A browser supplies cookies implicitly. Mutations require an explicit
        # Origin from a configured application or an explicit bearer credential.
        configured = os.environ.get("CORS_ORIGINS", "") + "," + os.environ.get("PUBLIC_APP_ORIGIN", "")
        allowed = {value.strip().rstrip("/") for value in configured.split(",")} - {"", "*", "null"}
        if request.headers.get("origin") not in allowed:
            telemetry.increment("auth_invalid")
            raise HTTPException(status_code=403, detail="Cookie session origin is not authorized")
    claims = verify_session_token(token)
    return {"user_id": claims["sub"], "session_id": claims.get("sid"), "claims": claims}

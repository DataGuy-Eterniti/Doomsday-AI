"""Fail-closed local-demo access control; no inference or administrative public endpoints."""
from __future__ import annotations

import base64
import os
import secrets
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from fastapi.responses import HTMLResponse, JSONResponse


@dataclass(frozen=True)
class AccessConfig:
    analyst: str = ""
    password: str = field(default="", repr=False)
    viewer: str = ""
    viewer_password: str = field(default="", repr=False)
    requests_per_minute: int = 120

    def __post_init__(self):
        for name, password in ((self.analyst, self.password), (self.viewer, self.viewer_password)):
            if bool(name) != bool(password) or (password and len(password) < 16):
                raise ValueError("UI accounts require a name and a password of at least 16 characters")
            if name and (":" in name or not name.strip() or len(name) > 80 or not name.isascii()):
                raise ValueError("UI identity must be an ASCII human name, at most 80 characters")
        if self.viewer and self.viewer == self.analyst:
            raise ValueError("viewer and analyst must have distinct identities")

    @classmethod
    def from_env(cls):
        from dotenv import dotenv_values
        from src.provenance import REPO_ROOT
        values = {**dotenv_values(REPO_ROOT / ".env"), **os.environ}
        return cls(*(values.get(k) or "" for k in (
            "UI_ANALYST_USERNAME", "UI_ANALYST_PASSWORD", "UI_VIEWER_USERNAME", "UI_VIEWER_PASSWORD")))


def install_security(app, config: AccessConfig, *, demo_mode: bool = False, public: bool = False,
                     live_post: bool = False):
    """``public``: read-only demo reachable beyond loopback (approved hosting only). ``live_post``: also accept
    the single bounded-live POST route in demo mode, with same-origin, size and CSRF checks."""
    csrf = secrets.token_urlsafe(32)
    buckets, lock = OrderedDict(), threading.Lock()
    app.state.access = config
    app.state.demo_mode = demo_mode
    app.state.csrf_token = csrf

    @app.middleware("http")
    async def guard(request, call_next):
        now = time.monotonic()
        peer = request.client.host if request.client else "unknown"
        with lock:
            if peer not in buckets and len(buckets) >= 4096:
                buckets.popitem(last=False)
            bucket = buckets.setdefault(peer, deque())
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            if len(bucket) >= config.requests_per_minute:
                return JSONResponse({"detail": "request rate limit exceeded"}, 429, headers={"Retry-After": "60"})
            bucket.append(now)
        if request.url.path == "/healthz":
            return JSONResponse({"ok": True})
        if request.url.path == "/demo" and request.method in ("GET", "HEAD"):
            return HTMLResponse("<h1>DOOMSDAYAI</h1><p>Public demonstration: analyst sign-in is required to view evidence. "
                                "No public investigation, inference, case decision or administrative access.</p>")
        if demo_mode:
            # Opt-in password-free viewing is restricted to direct loopback requests.
            if not public and (peer not in {"127.0.0.1", "::1"}
                               or request.url.hostname not in {"127.0.0.1", "::1", "localhost"}):
                return JSONResponse({"detail": "Local demo requires loopback"}, 403)
            live_action = live_post and request.method == "POST" and request.url.path == "/live/run"
            if request.method not in ("GET", "HEAD") and not live_action:
                return JSONResponse({"detail": "Read-only demo; analyst authentication required for actions"}, 403)
            if live_action:
                if request.headers.get("sec-fetch-site") == "cross-site":
                    return JSONResponse({"detail": "Cross-site action refused"}, 403)
                origin = request.headers.get("origin")
                if origin and origin != str(request.base_url).rstrip("/"):
                    return JSONResponse({"detail": "Origin mismatch"}, 403)
                try:
                    length = int(request.headers.get("content-length", "0"))
                except ValueError:
                    return JSONResponse({"detail": "Invalid content length"}, 400)
                if length > 2048 or "transfer-encoding" in request.headers:
                    return JSONResponse({"detail": "Action body too large"}, 413)
            request.state.actor, request.state.role = "local-demo", "viewer"
            response = await call_next(request)
            response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                     "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                                     "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
                                                                "form-action " + ("'self'" if live_post else "'none'")})
            return response
        if not config.analyst:
            return JSONResponse({"detail": "Analyst access is disabled until UI credentials are configured."}, 503)
        username = password = ""
        try:
            scheme, encoded = request.headers.get("authorization", "").split(" ", 1)
            if scheme.lower() == "basic":
                username, password = base64.b64decode(encoded, validate=True).decode().split(":", 1)
        except (ValueError, UnicodeError):
            pass
        role = None
        for name, secret, candidate in ((config.analyst, config.password, "analyst"),
                                        (config.viewer, config.viewer_password, "viewer")):
            if name and secrets.compare_digest(username.encode(), name.encode()) and secrets.compare_digest(password.encode(), secret.encode()):
                role = candidate
        if role is None:
            return JSONResponse({"detail": "Authentication required"}, 401, headers={"WWW-Authenticate": 'Basic realm="DOOMSDAYAI"'})
        request.state.actor, request.state.role = username, role
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if role != "analyst":
                return JSONResponse({"detail": "Analyst role required"}, 403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Cross-site action refused"}, 403)
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Origin mismatch"}, 403)
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "Invalid content length"}, 400)
            if length > 8192 or "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "Action body too large"}, 413)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                                 "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'"})
        return response


def require_csrf(request, token: str):
    from fastapi import HTTPException
    if not secrets.compare_digest(token, request.app.state.csrf_token):
        raise HTTPException(403, "Invalid action token")

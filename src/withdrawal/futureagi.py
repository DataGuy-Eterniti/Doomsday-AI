"""Is Future AGI reachable from this computer? Trace ids are made locally, so an id alone does not prove delivery."""
from __future__ import annotations

import logging
import socket
import ssl
import time

HOST = "api.futureagi.com"
_cache: dict = {}


def handshake(host: str = HOST, timeout: float = 8, tls12: bool = False) -> str | None:
    """None if a TLS connection works, else the reason."""
    ctx = ssl.create_default_context()
    if tls12:
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    try:
        with socket.create_connection((host, 443), timeout=timeout) as raw, ctx.wrap_socket(raw, server_hostname=host):
            return None
    except socket.gaierror:
        return "the name could not be looked up (DNS)"
    except ssl.SSLError as exc:
        return f"the secure connection was cut off ({exc.reason or type(exc).__name__})"
    except OSError as exc:
        return f"no connection ({type(exc).__name__})"


def reachable(max_age: float = 60) -> bool:
    if time.monotonic() - _cache.get("at", -1e9) > max_age:
        _cache.update(at=time.monotonic(), ok=handshake() is None)
    return _cache["ok"]


def quiet() -> None:
    """The SDK and exporter repeat every network failure many times. The app reports it once, on the page."""
    for name in ("opentelemetry.exporter.otlp.proto.http.trace_exporter", "opentelemetry.sdk.trace.export",
                 "opentelemetry.sdk._shared_internal", "fi.evals.core.cloud_registry"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)


def diagnose() -> str | None:
    """Print where the connection breaks. Returns None if it works."""
    problem = handshake()
    if problem is None:
        print(f"{HOST}: connected.")
        return None
    print(f"{HOST}: {problem}")
    others = {h: handshake(h) for h in ("app.futureagi.com", "integrate.api.nvidia.com", "blockstream.info")}
    for h, p in others.items():
        print(f"{h}: {p or 'connected'}")
    if handshake(tls12=True) is None:
        print("It works with TLS 1.2, so something on this network mishandles TLS 1.3 to this server.")
    elif not others["integrate.api.nvidia.com"]:
        print("Other sites work, so your keys are not the cause. Open https://api.futureagi.com in a browser on this computer.\n"
              "'401 Unauthorized' there means the server is up and something here, often antivirus, cuts off Python.\n"
              "If the browser fails too, try your phone's hotspot. If that works, your usual network or VPN is the cause.")
    else:
        print("Other sites fail too. Check this computer's internet connection, VPN or antivirus.")
    return problem

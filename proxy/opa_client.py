# app/opa_client.py
import os
import threading
import time
from typing import Any

import httpx

OPA_URL = os.getenv("OPA_URL", "http://localhost:8181")
POLICY_DIR = os.getenv("POLICY_DIR", "policies/rego")


def opa_allow(input_obj: dict[str, Any]) -> bool:
    url = f"{OPA_URL}/v1/data/safety/allow"
    try:
        with httpx.Client(timeout=3) as c:
            r = c.post(url, json={"input": input_obj})
            r.raise_for_status()
            js = r.json()
        return bool(js.get("result", False))
    except Exception:
        # If OPA unavailable, be permissive by default
        return True


def _publish_bundle_to_opa(bundle_bytes: bytes) -> bool:
    # Simplified: OPA accepts bundle via /v1/bundles/<name>
    url = f"{OPA_URL}/v1/bundles/safety"
    try:
        with httpx.Client(timeout=5) as c:
            r = c.put(url, content=bundle_bytes)
            r.raise_for_status()
        return True
    except Exception:
        return False


def build_simple_bundle_from_files(policy_dir: str) -> bytes:
    # Create a trivial tarball-like byte payload for the OPA bundle API is out of scope.
    # For now return concatenated policies as bytes to push as a naive bundle.
    content = []
    try:
        for fname in os.listdir(policy_dir):
            if fname.endswith(".rego"):
                with open(os.path.join(policy_dir, fname), "r", encoding="utf-8") as f:
                    content.append(f"\n# === {fname} ===\n")
                    content.append(f.read())
    except Exception:
        pass
    return "\n".join(content).encode("utf-8")


def start_policy_hot_reload(poll_interval: float = 5.0):
    """Start a background thread to watch POLICY_DIR and push bundle to OPA when changed.

    This is intentionally simplistic: it polls the directory every poll_interval seconds.
    """

    def _watch():
        last_mtime = 0
        while True:
            try:
                m = 0
                for fname in os.listdir(POLICY_DIR):
                    if fname.endswith(".rego"):
                        p = os.path.join(POLICY_DIR, fname)
                        m = max(m, os.path.getmtime(p))
                if m and m > last_mtime:
                    last_mtime = m
                    bundle = build_simple_bundle_from_files(POLICY_DIR)
                    _publish_bundle_to_opa(bundle)
            except Exception:
                pass
            time.sleep(poll_interval)

    t = threading.Thread(target=_watch, daemon=True)
    t.start()

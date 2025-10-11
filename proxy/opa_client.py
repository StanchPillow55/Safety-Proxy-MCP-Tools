# app/opa_client.py
import os, tarfile, hashlib, json, httpx, pathlib, time
from typing import Any

OPA_URL = os.getenv("OPA_URL", "http://localhost:8181")  # OPA server
BUNDLE_SRC = os.getenv("POLICY_SRC", "policies/rego")    # source .rego and data.json
BUNDLE_OUT_DIR = os.getenv("BUNDLE_DIR", "policies/rego_bundle")  # served at /bundles
BUNDLE_NAME = os.getenv("BUNDLE_NAME", "bundle.tar.gz")

def build_bundle() -> tuple[str, str]:
    os.makedirs(BUNDLE_OUT_DIR, exist_ok=True)
    out_path = os.path.join(BUNDLE_OUT_DIR, BUNDLE_NAME)
    with tarfile.open(out_path, "w:gz") as tar:
        src = pathlib.Path(BUNDLE_SRC)
        for p in src.rglob("*"):
            tar.add(p, arcname=str(p.relative_to(src)))
        # add manifest with revision
        manifest = {"revision": str(int(time.time()))}
        mpath = os.path.join(BUNDLE_OUT_DIR, ".manifest.json")
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f)
        tar.add(mpath, arcname=".manifest")
    sha = hashlib.sha256(open(out_path, "rb").read()).hexdigest()
    return out_path, sha

async def opa_push_bundle_status(revision: str):
    # Optional: inform OPA to download a new bundle if using bundle API with discovery;
    # in simplest mode, configure OPA to poll /bundles/bundle.tar.gz.
    return {"ok": True, "revision": revision}

def opa_evaluate(package_path: str, input_obj: dict[str, Any]) -> dict[str, Any]:
    # Calls data.<package_path> expecting {"result": {...}}
    url = f"{OPA_URL}/v1/data/{package_path}"
    with httpx.Client(timeout=3) as c:
        r = c.post(url, json={"input": input_obj})
    if r.status_code >= 400:
        return {"allow": None, "rules_hit": [], "policy_sha": None}
    js = r.json()
    result = js.get("result", {})
    # Optionally embed policy hash if your policy returns it
    return {
        "allow": result.get("allow", True),
        "rules_hit": result.get("rules_hit", []),
        "policy_sha": result.get("policy_sha"),
    }

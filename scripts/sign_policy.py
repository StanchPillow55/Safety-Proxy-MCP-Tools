#!/usr/bin/env python3
"""Policy Bundle Signing Tool

Signs policy bundles with Ed25519 signatures to ensure integrity and authenticity.

Usage:
    python scripts/sign_policy.py --rego-dir policies/rego --dsl-dir policies/dsl --output artifacts/policy/

Environment variables:
    SIGN_PRIVATE_KEY: Base64-encoded Ed25519 private key (32 bytes)

The script:
1. Computes SHA256 hash of all policy files (same as PolicyManager)
2. Signs the hash with Ed25519 private key
3. Stores signature metadata in artifacts/policy/signature.json

Signature metadata format:
{
    "bundle_hash": "sha256:abcdef...",
    "signature": "base64-encoded-signature",
    "algorithm": "Ed25519",
    "timestamp": "2025-01-15T12:00:00Z",
    "signer": "ci-pipeline|admin|<username>"
}
"""

import argparse
import base64
import hashlib
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def compute_bundle_hash(rego_files: Dict[str, str], dsl_files: Dict[str, str]) -> str:
    """Compute SHA256 hash of policy bundle.
    
    This uses the same algorithm as PolicyManager to ensure consistency.
    
    Args:
        rego_files: Dict mapping file paths to content
        dsl_files: Dict mapping file paths to content
        
    Returns:
        Hex-encoded SHA256 hash
    """
    hasher = hashlib.sha256()

    # Hash rego files (sorted by path)
    for path in sorted(rego_files.keys()):
        hasher.update(path.encode("utf-8"))
        hasher.update(rego_files[path].encode("utf-8"))

    # Hash DSL files (sorted by path)
    for path in sorted(dsl_files.keys()):
        hasher.update(path.encode("utf-8"))
        hasher.update(dsl_files[path].encode("utf-8"))

    return hasher.hexdigest()


def load_policy_files(rego_dir: Path, dsl_dir: Path) -> tuple:
    """Load all policy files from directories.
    
    Args:
        rego_dir: Directory containing .rego files
        dsl_dir: Directory containing .py DSL files
        
    Returns:
        Tuple of (rego_files, dsl_files) dicts
    """
    rego_files = {}
    dsl_files = {}

    # Load Rego files
    if rego_dir.exists():
        for file_path in rego_dir.rglob("*.rego"):
            with open(file_path, "r") as f:
                content = f.read()
                rego_files[str(file_path)] = content
        logger.info(f"Loaded {len(rego_files)} Rego policy files")
    else:
        logger.warning(f"Rego directory not found: {rego_dir}")

    # Load DSL files
    if dsl_dir.exists():
        for file_path in dsl_dir.rglob("*.py"):
            with open(file_path, "r") as f:
                content = f.read()
                dsl_files[str(file_path)] = content
        logger.info(f"Loaded {len(dsl_files)} DSL policy files")
    else:
        logger.warning(f"DSL directory not found: {dsl_dir}")

    if not rego_files and not dsl_files:
        raise ValueError("No policy files found to sign")

    return rego_files, dsl_files


def load_private_key() -> Ed25519PrivateKey:
    """Load Ed25519 private key from environment.
    
    Returns:
        Ed25519PrivateKey instance
        
    Raises:
        ValueError: If SIGN_PRIVATE_KEY not set or invalid
    """
    private_key_b64 = os.getenv("SIGN_PRIVATE_KEY")
    if not private_key_b64:
        raise ValueError(
            "SIGN_PRIVATE_KEY environment variable not set. "
            "Generate with: python -c \"from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; "
            "import base64; key = Ed25519PrivateKey.generate(); "
            "print('Private:', base64.b64encode(key.private_bytes_raw()).decode()); "
            "print('Public:', base64.b64encode(key.public_key().public_bytes_raw()).decode())\""
        )

    try:
        private_key_bytes = base64.b64decode(private_key_b64)
        if len(private_key_bytes) != 32:
            raise ValueError(f"Invalid private key length: {len(private_key_bytes)} (expected 32)")
        
        private_key = Ed25519PrivateKey.from_private_bytes(private_key_bytes)
        logger.info("Loaded Ed25519 private key from SIGN_PRIVATE_KEY")
        return private_key
    except Exception as e:
        raise ValueError(f"Failed to load private key: {e}")


def sign_bundle(bundle_hash: str, private_key: Ed25519PrivateKey) -> str:
    """Sign policy bundle hash with Ed25519.
    
    Args:
        bundle_hash: Hex-encoded SHA256 hash
        private_key: Ed25519 private key
        
    Returns:
        Base64-encoded signature
    """
    # Sign the hash bytes
    hash_bytes = bytes.fromhex(bundle_hash)
    signature_bytes = private_key.sign(hash_bytes)
    
    # Encode to base64 for storage
    signature_b64 = base64.b64encode(signature_bytes).decode("ascii")
    logger.info(f"Generated Ed25519 signature for bundle hash {bundle_hash[:16]}...")
    return signature_b64


def save_signature_metadata(
    output_dir: Path,
    bundle_hash: str,
    signature: str,
    signer: str,
):
    """Save signature metadata to JSON file.
    
    Args:
        output_dir: Directory to save signature.json
        bundle_hash: SHA256 hash of bundle
        signature: Base64-encoded Ed25519 signature
        signer: Identity of signer (username, CI pipeline, etc.)
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    signature_file = output_dir / "signature.json"

    metadata = {
        "bundle_hash": f"sha256:{bundle_hash}",
        "signature": signature,
        "algorithm": "Ed25519",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "signer": signer,
    }

    with open(signature_file, "w") as f:
        json.dump(metadata, f, indent=2)

    logger.info(f"Saved signature metadata to {signature_file}")
    logger.info(f"  Bundle hash: {bundle_hash}")
    logger.info(f"  Signer: {signer}")
    logger.info(f"  Timestamp: {metadata['timestamp']}")


def main():
    parser = argparse.ArgumentParser(
        description="Sign policy bundles with Ed25519 signatures",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--rego-dir",
        type=Path,
        default=Path("policies/rego"),
        help="Directory containing Rego policy files (default: policies/rego)",
    )
    parser.add_argument(
        "--dsl-dir",
        type=Path,
        default=Path("policies/dsl"),
        help="Directory containing DSL policy files (default: policies/dsl)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/policy"),
        help="Output directory for signature.json (default: artifacts/policy)",
    )
    parser.add_argument(
        "--signer",
        type=str,
        default=os.getenv("USER", "unknown"),
        help="Identity of signer (default: $USER env var)",
    )

    args = parser.parse_args()

    try:
        # Load policy files
        logger.info("Loading policy files...")
        rego_files, dsl_files = load_policy_files(args.rego_dir, args.dsl_dir)

        # Compute bundle hash
        logger.info("Computing bundle hash...")
        bundle_hash = compute_bundle_hash(rego_files, dsl_files)

        # Load private key
        logger.info("Loading private key...")
        private_key = load_private_key()

        # Sign bundle
        logger.info("Signing bundle...")
        signature = sign_bundle(bundle_hash, private_key)

        # Save signature metadata
        logger.info("Saving signature metadata...")
        save_signature_metadata(args.output, bundle_hash, signature, args.signer)

        logger.info("✓ Policy bundle signed successfully")
        return 0

    except Exception as e:
        logger.error(f"✗ Failed to sign policy bundle: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import BASE_DIR, DB_PATH, DOCS_DATA_PATH, DOCS_ENC_DATA_PATH, ENV_PATH
from db import build_analytics_payload

PBKDF2_ITERATIONS = 120_000


def load_passcode() -> str | None:
    """Load DASHBOARD_PASSCODE from environment or local .env file."""
    val = os.environ.get("DASHBOARD_PASSCODE", "").strip()
    if val:
        return val
    if ENV_PATH.exists():
        for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "DASHBOARD_PASSCODE":
                cleaned = v.strip().strip('"').strip("'")
                if cleaned:
                    return cleaned
    return None


def encrypt_payload(payload: dict[str, Any], passcode: str) -> dict[str, Any]:
    """Encrypt JSON payload using PBKDF2-HMAC-SHA256 + AES-256-GCM (Web Crypto compatible)."""
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    salt = secrets.token_bytes(16)
    iv = secrets.token_bytes(12)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        passcode.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
        dklen=32,
    )
    ciphertext = AESGCM(key).encrypt(iv, plaintext, None)
    return {
        "v": 1,
        "alg": "AES-256-GCM",
        "kdf": "PBKDF2-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


def export_dashboard_json(db_path: Path | None = None, out_path: Path | None = None) -> dict[str, Any]:
    """Generate encrypted dashboard.enc.json (if passcode is configured) for GitHub Pages."""
    payload = build_analytics_payload(db_path or DB_PATH)
    passcode = load_passcode()

    if passcode:
        target = out_path or DOCS_ENC_DATA_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        enc_blob = encrypt_payload(payload, passcode)
        target.write_text(json.dumps(enc_blob, ensure_ascii=False, indent=2), encoding="utf-8")
        # Remove any old cleartext snapshot in docs/data/
        if DOCS_DATA_PATH.exists():
            try:
                DOCS_DATA_PATH.unlink()
            except OSError:
                pass
        return {
            "status": "ok",
            "encrypted": True,
            "path": str(target),
            "generated_at": payload["generated_at"],
            "total_deals": payload["overview"]["total_deals"],
            "flight_deals": payload["overview"]["flight_deals_count"],
            "tracked_drops": payload["drop_summary"]["tracked_departures"],
        }

    # Fallback if no passcode is set
    target = out_path or DOCS_DATA_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "status": "ok",
        "encrypted": False,
        "path": str(target),
        "generated_at": payload["generated_at"],
        "total_deals": payload["overview"]["total_deals"],
        "flight_deals": payload["overview"]["flight_deals_count"],
        "tracked_drops": payload["drop_summary"]["tracked_departures"],
    }


def _run_git(args: list[str], cwd: Path = BASE_DIR) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def sync_to_github(commit_message: str | None = None) -> dict[str, Any]:
    """Commit updated encrypted docs/data/dashboard.enc.json and push to GitHub Pages remote."""
    if not (BASE_DIR / ".git").exists():
        return {"status": "skipped", "reason": "Git repository not initialized"}

    rem = _run_git(["remote"])
    if rem.returncode != 0 or not rem.stdout.strip():
        return {"status": "skipped", "reason": "No Git remote configured"}

    target = DOCS_ENC_DATA_PATH if DOCS_ENC_DATA_PATH.exists() else DOCS_DATA_PATH
    rel_data = str(target.relative_to(BASE_DIR)).replace("\\", "/")
    _run_git(["add", rel_data])

    diff = _run_git(["diff", "--cached", "--quiet"])
    if diff.returncode == 0:
        return {"status": "no_changes", "message": "資料無變動，略過推送"}

    msg = commit_message or f"data: update encrypted flight deals snapshot ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
    commit = _run_git(["commit", "-m", msg])
    if commit.returncode != 0:
        return {"status": "error", "step": "commit", "error": commit.stderr or commit.stdout}

    push = _run_git(["push", "origin", "main"])
    if push.returncode != 0:
        return {"status": "error", "step": "push", "error": push.stderr or push.stdout}

    return {"status": "pushed", "message": msg}

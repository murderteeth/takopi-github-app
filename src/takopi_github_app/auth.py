from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import jwt

from .config import GhAppConfig

GITHUB_API = "https://api.github.com"


def build_jwt(app_id: int, private_key: bytes) -> str:
    now = int(time.time())
    payload = {
        "iss": str(app_id),
        "iat": now - 60,
        "exp": now + 600,
    }
    return jwt.encode(payload, private_key, algorithm="RS256")


async def _fetch_installation_token(
    config: GhAppConfig,
) -> tuple[str, str]:
    token_jwt = build_jwt(config.app_id, config.private_key)
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{GITHUB_API}/app/installations/{config.installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {token_jwt}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    return data["token"], data["expires_at"]


async def fetch_app_slug(config: GhAppConfig) -> str:
    token_jwt = build_jwt(config.app_id, config.private_key)
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{GITHUB_API}/app",
            headers={
                "Authorization": f"Bearer {token_jwt}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    return data["slug"]


class TokenManager:
    def __init__(self, config: GhAppConfig) -> None:
        self._config = config
        self._token: str | None = None
        self._expires_at: datetime | None = None
        self._lock = asyncio.Lock()

    def token_info(self) -> dict[str, Any]:
        if self._token is None:
            return {"status": "no token"}
        now = datetime.now(timezone.utc)
        if self._expires_at and self._expires_at > now:
            remaining = self._expires_at - now
            return {
                "status": "valid",
                "expires_at": self._expires_at.isoformat(),
                "remaining_minutes": int(remaining.total_seconds() / 60),
            }
        return {"status": "expired"}

    async def get_token(self) -> str:
        async with self._lock:
            if self._token and self._expires_at:
                now = datetime.now(timezone.utc)
                if (self._expires_at - now).total_seconds() > 300:
                    return self._token
            token, expires_at_str = await _fetch_installation_token(self._config)
            self._token = token
            self._expires_at = datetime.fromisoformat(expires_at_str)
            return self._token


def write_token_cache(git_dir: Path, token: str, config: GhAppConfig) -> Path:
    cache_path = git_dir / "takopi-ghapp-token.json"
    now = int(time.time())
    data = {
        "token": token,
        "expires_at": now + 3600,
        "app_id": config.app_id,
        "installation_id": config.installation_id,
        "private_key_path": str(config.private_key_path),
    }
    cache_path.write_text(json.dumps(data))
    return cache_path


def read_token_cache(git_dir: Path) -> dict[str, Any] | None:
    cache_path = git_dir / "takopi-ghapp-token.json"
    if not cache_path.exists():
        return None
    try:
        return json.loads(cache_path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


CREDENTIAL_HELPER_TEMPLATE = """\
#!{python}
import json
import sys
import time
from pathlib import Path

CACHE_PATH = Path({cache_path!r})


def refresh_token():
    import httpx
    import jwt

    cache = json.loads(CACHE_PATH.read_text())
    pem = Path(cache["private_key_path"]).read_bytes()
    app_id = cache["app_id"]
    installation_id = cache["installation_id"]

    now = int(time.time())
    payload = {{"iss": app_id, "iat": now - 60, "exp": now + 600}}
    token_jwt = jwt.encode(payload, pem, algorithm="RS256")

    resp = httpx.post(
        f"https://api.github.com/app/installations/{{installation_id}}/access_tokens",
        headers={{
            "Authorization": f"Bearer {{token_jwt}}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }},
    )
    resp.raise_for_status()
    data = resp.json()

    cache["token"] = data["token"]
    from datetime import datetime, timezone
    expires_dt = datetime.fromisoformat(data["expires_at"])
    cache["expires_at"] = int(expires_dt.timestamp())
    CACHE_PATH.write_text(json.dumps(cache))
    return data["token"]


def main():
    if len(sys.argv) < 2 or sys.argv[1] != "get":
        sys.exit(0)

    if not CACHE_PATH.exists():
        sys.exit(1)

    cache = json.loads(CACHE_PATH.read_text())
    token = cache.get("token")
    expires_at = cache.get("expires_at", 0)

    if not token or time.time() > expires_at - 300:
        try:
            token = refresh_token()
        except Exception:
            sys.exit(1)

    print("protocol=https")
    print("host=github.com")
    print(f"username=x-access-token")
    print(f"password={{token}}")


if __name__ == "__main__":
    main()
"""

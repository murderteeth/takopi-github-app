from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from takopi.api import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class GhAppConfig:
    app_id: int
    private_key_path: Path
    private_key: bytes
    installation_id: int
    users: dict[str, str]


def parse_config(plugin_config: dict[str, Any]) -> GhAppConfig:
    if not plugin_config:
        raise ValueError("missing [plugins.ghapp] configuration")

    app_id = plugin_config.get("app_id")
    if app_id is None:
        raise ValueError("missing required field: app_id")
    try:
        app_id = int(app_id)
    except (TypeError, ValueError):
        raise ValueError(f"app_id must be an integer, got {app_id!r}")

    installation_id = plugin_config.get("installation_id")
    if installation_id is None:
        raise ValueError("missing required field: installation_id")
    try:
        installation_id = int(installation_id)
    except (TypeError, ValueError):
        raise ValueError(
            f"installation_id must be an integer, got {installation_id!r}"
        )

    pem_path_raw = plugin_config.get("private_key_path")
    if pem_path_raw is None:
        raise ValueError("missing required field: private_key_path")
    pem_path = Path(pem_path_raw).expanduser()
    if not pem_path.exists():
        raise ValueError(f"private key file not found: {pem_path}")
    private_key = pem_path.read_bytes()

    # warn if PEM is inside a git repo
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            cwd=pem_path.parent,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            logger.warning(
                "private key is inside a git repo — consider moving it outside",
                path=str(pem_path),
            )
    except FileNotFoundError:
        pass

    users_raw = plugin_config.get("users", {})
    users = {str(k): str(v) for k, v in users_raw.items()}

    return GhAppConfig(
        app_id=app_id,
        private_key_path=pem_path,
        private_key=private_key,
        installation_id=installation_id,
        users=users,
    )

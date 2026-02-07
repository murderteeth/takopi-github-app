from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from .auth import CREDENTIAL_HELPER_TEMPLATE, write_token_cache
from .config import GhAppConfig


def find_git_dir(project_path: Path) -> Path | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            cwd=project_path,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return None
        git_dir = result.stdout.strip()
        resolved = (project_path / git_dir).resolve()
        return resolved if resolved.is_dir() else None
    except FileNotFoundError:
        return None


def write_credential_helper(git_dir: Path, config: GhAppConfig) -> Path:
    helper_path = git_dir / "takopi-ghapp-credential-helper"
    cache_path = str(git_dir / "takopi-ghapp-token.json")
    script = CREDENTIAL_HELPER_TEMPLATE.format(
        python=sys.executable,
        cache_path=cache_path,
    )
    helper_path.write_text(script)
    helper_path.chmod(helper_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
    return helper_path


def setup_git_identity(
    git_dir: Path, app_id: int, app_slug: str, config: GhAppConfig
) -> list[str]:
    actions: list[str] = []
    project_path = git_dir.parent

    user_name = f"{app_slug}[bot]"
    user_email = f"{app_id}+{app_slug}[bot]@users.noreply.github.com"

    subprocess.run(
        ["git", "config", "user.name", user_name],
        cwd=project_path,
        check=True,
    )
    actions.append(f"user.name = {user_name}")

    subprocess.run(
        ["git", "config", "user.email", user_email],
        cwd=project_path,
        check=True,
    )
    actions.append(f"user.email = {user_email}")

    helper_path = write_credential_helper(git_dir, config)
    subprocess.run(
        ["git", "config", "credential.helper", str(helper_path)],
        cwd=project_path,
        check=True,
    )
    actions.append(f"credential.helper = {helper_path}")

    return actions


def teardown_git_identity(git_dir: Path) -> list[str]:
    actions: list[str] = []
    project_path = git_dir.parent

    # check current values to see if they're ours
    for key in ("user.name", "user.email", "credential.helper"):
        result = subprocess.run(
            ["git", "config", "--local", key],
            cwd=project_path,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            value = result.stdout.strip()
            is_ours = (
                (key == "user.name" and value.endswith("[bot]"))
                or (key == "user.email" and "[bot]@users.noreply.github.com" in value)
                or (key == "credential.helper" and "takopi-ghapp" in value)
            )
            if is_ours:
                subprocess.run(
                    ["git", "config", "--local", "--unset", key],
                    cwd=project_path,
                )
                actions.append(f"removed {key}")

    # remove helper script and token cache
    for name in ("takopi-ghapp-credential-helper", "takopi-ghapp-token.json"):
        path = git_dir / name
        if path.exists():
            path.unlink()
            actions.append(f"removed {name}")

    return actions


def read_git_identity(git_dir: Path) -> dict[str, str | None]:
    project_path = git_dir.parent
    identity: dict[str, str | None] = {}
    for key in ("user.name", "user.email", "credential.helper"):
        result = subprocess.run(
            ["git", "config", "--local", key],
            cwd=project_path,
            capture_output=True,
            text=True,
        )
        identity[key] = result.stdout.strip() if result.returncode == 0 else None
    return identity


def check_remote_protocol(project_path: Path) -> str | None:
    result = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=project_path,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    url = result.stdout.strip()
    if url.startswith("git@") or url.startswith("ssh://"):
        return "ssh"
    if url.startswith("https://"):
        return "https"
    return "unknown"

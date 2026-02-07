from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from takopi.api import read_config, write_config

from .auth import GITHUB_API

_user_info_cache: dict[str, tuple[str, str]] = {}


def lookup_github_username(
    sender_id: int | None, users: dict[str, str]
) -> str | None:
    if sender_id is None:
        return None
    return users.get(str(sender_id))


async def fetch_github_user_info(
    username: str, token: str
) -> tuple[str, str]:
    if username in _user_info_cache:
        return _user_info_cache[username]

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{GITHUB_API}/users/{username}",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()
        data = resp.json()

    name = data.get("name") or username
    email = data.get("email")
    if not email:
        user_id = data.get("id", 0)
        email = f"{user_id}+{username}@users.noreply.github.com"

    _user_info_cache[username] = (name, email)
    return name, email


async def get_coauthor_line(
    sender_id: int | None, users: dict[str, str], token: str
) -> str | None:
    username = lookup_github_username(sender_id, users)
    if username is None:
        return None
    name, email = await fetch_github_user_info(username, token)
    return f"Co-authored-by: {name} <{email}>"


def add_user_mapping(
    config_path: Path, sender_id: str, github_username: str
) -> None:
    config = read_config(config_path)
    plugins = config.setdefault("plugins", {})
    ghapp = plugins.setdefault("ghapp", {})
    users = ghapp.setdefault("users", {})
    users[sender_id] = github_username
    write_config(config, config_path)

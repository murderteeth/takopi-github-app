from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from takopi_github_app.users import (
    _user_info_cache,
    add_user_mapping,
    fetch_github_user_info,
    get_coauthor_line,
    lookup_github_username,
)


def test_mapped_sender_returns_username():
    users = {"111222333": "alice"}
    assert lookup_github_username(111222333, users) == "alice"


def test_unmapped_sender_returns_none():
    users = {"111222333": "alice"}
    assert lookup_github_username(999999999, users) is None


def test_none_sender_returns_none():
    users = {"111222333": "alice"}
    assert lookup_github_username(None, users) is None


async def test_coauthor_line_format():
    users = {"111222333": "alice"}

    with patch(
        "takopi_github_app.users.fetch_github_user_info",
        new_callable=AsyncMock,
        return_value=("Alice Smith", "alice@example.com"),
    ):
        line = await get_coauthor_line(111222333, users, "fake-token")

    assert line == "Co-authored-by: Alice Smith <alice@example.com>"


async def test_coauthor_line_unmapped():
    users = {"111222333": "alice"}
    line = await get_coauthor_line(999999999, users, "fake-token")
    assert line is None


async def test_coauthor_line_none_sender():
    users = {"111222333": "alice"}
    line = await get_coauthor_line(None, users, "fake-token")
    assert line is None


async def test_user_info_caching():
    _user_info_cache.clear()
    _user_info_cache["alice"] = ("Alice Cached", "cached@example.com")

    name, email = await fetch_github_user_info("alice", "fake-token")
    assert name == "Alice Cached"
    assert email == "cached@example.com"

    _user_info_cache.clear()


def test_adduser_updates_toml(tmp_path):
    config_path = tmp_path / "takopi.toml"
    config_path.write_text(
        '[plugins.ghapp]\napp_id = 123\ninstallation_id = 456\nprivate_key_path = "/tmp/k.pem"\n'
    )

    add_user_mapping(config_path, "111222333", "alice")

    content = config_path.read_text()
    assert "alice" in content
    assert "111222333" in content

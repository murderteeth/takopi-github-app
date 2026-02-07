from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import AsyncMock, patch

import jwt
import pytest

from takopi_github_app.auth import (
    TokenManager,
    build_jwt,
    read_token_cache,
    write_token_cache,
)


def test_jwt_headers(parsed_config):
    token = build_jwt(parsed_config.app_id, parsed_config.private_key)
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256"
    assert header["typ"] == "JWT"


def test_jwt_claims(parsed_config):
    token = build_jwt(parsed_config.app_id, parsed_config.private_key)
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["iss"] == str(parsed_config.app_id)
    assert "iat" in claims
    assert "exp" in claims
    assert claims["exp"] - claims["iat"] == 660  # 10min + 60s clock drift


def test_jwt_valid_signature(parsed_config):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    private_key = load_pem_private_key(parsed_config.private_key, password=None)
    public_key = private_key.public_key()

    token = build_jwt(parsed_config.app_id, parsed_config.private_key)
    claims = jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
        options={"verify_exp": False},
    )
    assert claims["iss"] == str(parsed_config.app_id)


async def test_token_manager_caches(parsed_config):
    tm = TokenManager(parsed_config)
    future_time = "2099-01-01T00:00:00Z"

    with patch(
        "takopi_github_app.auth._fetch_installation_token",
        new_callable=AsyncMock,
        return_value=("ghs_test_token_123", future_time),
    ) as mock_fetch:
        token1 = await tm.get_token()
        token2 = await tm.get_token()

    assert token1 == "ghs_test_token_123"
    assert token2 == "ghs_test_token_123"
    assert mock_fetch.call_count == 1


async def test_token_manager_refreshes_on_expiry(parsed_config):
    tm = TokenManager(parsed_config)
    past_time = "2020-01-01T00:00:00Z"
    future_time = "2099-01-01T00:00:00Z"

    with patch(
        "takopi_github_app.auth._fetch_installation_token",
        new_callable=AsyncMock,
        side_effect=[
            ("ghs_old_token", past_time),
            ("ghs_new_token", future_time),
        ],
    ) as mock_fetch:
        token1 = await tm.get_token()
        token2 = await tm.get_token()

    assert token1 == "ghs_old_token"
    assert token2 == "ghs_new_token"
    assert mock_fetch.call_count == 2


async def test_token_manager_no_concurrent_race(parsed_config):
    tm = TokenManager(parsed_config)
    future_time = "2099-01-01T00:00:00Z"
    call_count = 0

    async def slow_fetch(config):
        nonlocal call_count
        call_count += 1
        await asyncio.sleep(0.05)
        return ("ghs_token", future_time)

    with patch(
        "takopi_github_app.auth._fetch_installation_token",
        new_callable=AsyncMock,
        side_effect=slow_fetch,
    ):
        results = await asyncio.gather(
            tm.get_token(), tm.get_token(), tm.get_token()
        )

    assert all(t == "ghs_token" for t in results)
    assert call_count == 1


def test_token_cache_roundtrip(tmp_path, parsed_config):
    git_dir = tmp_path / ".git"
    git_dir.mkdir()

    write_token_cache(git_dir, "ghs_cached_token", parsed_config)
    cache = read_token_cache(git_dir)

    assert cache is not None
    assert cache["token"] == "ghs_cached_token"
    assert cache["app_id"] == parsed_config.app_id
    assert cache["installation_id"] == parsed_config.installation_id
    assert "expires_at" in cache


def test_read_token_cache_missing(tmp_path):
    assert read_token_cache(tmp_path) is None


def test_token_info_no_token(parsed_config):
    tm = TokenManager(parsed_config)
    assert tm.token_info()["status"] == "no token"

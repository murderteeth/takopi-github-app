from __future__ import annotations

import pytest

from takopi_github_app.config import GhAppConfig, parse_config


def test_valid_config_parses(sample_config):
    config = parse_config(sample_config)
    assert isinstance(config, GhAppConfig)
    assert config.app_id == 123456
    assert config.installation_id == 789012
    assert config.private_key.startswith(b"-----BEGIN PRIVATE KEY-----")
    assert config.users == {"111222333": "alice"}


def test_missing_app_id_raises(sample_config):
    del sample_config["app_id"]
    with pytest.raises(ValueError, match="app_id"):
        parse_config(sample_config)


def test_missing_installation_id_raises(sample_config):
    del sample_config["installation_id"]
    with pytest.raises(ValueError, match="installation_id"):
        parse_config(sample_config)


def test_missing_private_key_path_raises(sample_config):
    del sample_config["private_key_path"]
    with pytest.raises(ValueError, match="private_key_path"):
        parse_config(sample_config)


def test_nonexistent_pem_raises(sample_config, tmp_path):
    sample_config["private_key_path"] = str(tmp_path / "nonexistent.pem")
    with pytest.raises(ValueError, match="not found"):
        parse_config(sample_config)


def test_users_mapping_parses(sample_config):
    sample_config["users"]["999888777"] = "bob"
    config = parse_config(sample_config)
    assert config.users == {"111222333": "alice", "999888777": "bob"}


def test_empty_config_raises():
    with pytest.raises(ValueError, match="missing"):
        parse_config({})


def test_users_default_empty(sample_config):
    del sample_config["users"]
    config = parse_config(sample_config)
    assert config.users == {}


def test_users_keys_coerced_to_strings(sample_config):
    sample_config["users"] = {111222333: "alice"}
    config = parse_config(sample_config)
    assert "111222333" in config.users

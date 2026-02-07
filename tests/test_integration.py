from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from takopi_github_app.auth import write_token_cache
from takopi_github_app.gitcfg import (
    find_git_dir,
    setup_git_identity,
    teardown_git_identity,
    write_credential_helper,
)

pytestmark = pytest.mark.skipif(
    not shutil.which("git"), reason="git not available"
)


def test_setup_then_commit(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    # verify git config
    result = subprocess.run(
        ["git", "config", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "my-bot[bot]"

    result = subprocess.run(
        ["git", "config", "user.email"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "123456+my-bot[bot]@users.noreply.github.com"

    # make a commit
    test_file = git_repo / "test.txt"
    test_file.write_text("hello")
    subprocess.run(["git", "add", "test.txt"], cwd=str(git_repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "test commit"],
        cwd=str(git_repo),
        check=True,
        capture_output=True,
    )

    # verify commit author
    result = subprocess.run(
        ["git", "log", "--format=%an <%ae>", "-1"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert "my-bot[bot]" in result.stdout
    assert "123456+my-bot[bot]@users.noreply.github.com" in result.stdout


def test_teardown_removes_entries(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    actions = teardown_git_identity(git_dir)
    assert len(actions) >= 3

    result = subprocess.run(
        ["git", "config", "--local", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0  # not set


def test_credential_helper_produces_output(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)

    # write a valid token cache
    write_token_cache(git_dir, "ghs_test_token_for_helper", parsed_config)

    # write the helper
    helper_path = write_credential_helper(git_dir, parsed_config)
    assert helper_path.exists()
    assert os.access(helper_path, os.X_OK)

    # make the token not expire (fake future expiry)
    cache_path = git_dir / "takopi-ghapp-token.json"
    cache = json.loads(cache_path.read_text())
    cache["expires_at"] = 9999999999
    cache_path.write_text(json.dumps(cache))

    # run the helper with "get" argument
    result = subprocess.run(
        [str(helper_path), "get"],
        capture_output=True,
        text=True,
        cwd=str(git_repo),
    )

    assert "protocol=https" in result.stdout
    assert "host=github.com" in result.stdout
    assert "username=x-access-token" in result.stdout
    assert "password=ghs_test_token_for_helper" in result.stdout


def test_idempotent_setup(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    result = subprocess.run(
        ["git", "config", "--local", "--get-all", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    names = result.stdout.strip().split("\n")
    assert len(names) == 1


def test_teardown_then_setup(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)
    teardown_git_identity(git_dir)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    result = subprocess.run(
        ["git", "config", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "my-bot[bot]"

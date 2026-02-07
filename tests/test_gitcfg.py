from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from takopi_github_app.gitcfg import (
    check_remote_protocol,
    find_git_dir,
    read_git_identity,
    setup_git_identity,
    teardown_git_identity,
    write_credential_helper,
)

pytestmark = pytest.mark.skipif(
    not shutil.which("git"), reason="git not available"
)


def test_find_git_dir(git_repo):
    git_dir = find_git_dir(git_repo)
    assert git_dir is not None
    assert git_dir.name == ".git"


def test_find_git_dir_not_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert find_git_dir(plain) is None


def test_setup_writes_correct_config(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    actions = setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    assert len(actions) >= 3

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

    result = subprocess.run(
        ["git", "config", "credential.helper"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert "takopi-ghapp" in result.stdout


def test_credential_helper_is_executable(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    helper_path = write_credential_helper(git_dir, parsed_config)
    assert helper_path.exists()
    assert os.access(helper_path, os.X_OK)


def test_credential_helper_content(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    helper_path = write_credential_helper(git_dir, parsed_config)
    content = helper_path.read_text()
    assert "x-access-token" in content
    assert "protocol=https" in content
    assert "host=github.com" in content


def test_teardown_removes_plugin_entries(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    setup_git_identity(git_dir, 123456, "my-bot", parsed_config)

    actions = teardown_git_identity(git_dir)
    assert len(actions) >= 3

    identity = read_git_identity(git_dir)
    assert identity["user.name"] is None
    assert identity["user.email"] is None
    assert identity["credential.helper"] is None


def test_teardown_preserves_non_plugin_entries(git_repo, parsed_config):
    git_dir = find_git_dir(git_repo)
    # set a non-bot user name first
    subprocess.run(
        ["git", "config", "user.name", "Regular User"],
        cwd=str(git_repo),
        check=True,
    )

    actions = teardown_git_identity(git_dir)
    # should not remove non-bot entries
    assert not any("user.name" in a for a in actions)

    result = subprocess.run(
        ["git", "config", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "Regular User"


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
    assert names[0] == "my-bot[bot]"


def test_check_remote_protocol_ssh(git_repo):
    subprocess.run(
        ["git", "remote", "add", "origin", "git@github.com:user/repo.git"],
        cwd=str(git_repo),
        check=True,
    )
    assert check_remote_protocol(git_repo) == "ssh"


def test_check_remote_protocol_https(git_repo):
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/user/repo.git"],
        cwd=str(git_repo),
        check=True,
    )
    assert check_remote_protocol(git_repo) == "https"


def test_check_remote_protocol_no_remote(git_repo):
    assert check_remote_protocol(git_repo) is None


def test_read_git_identity_empty(git_repo):
    git_dir = find_git_dir(git_repo)
    # teardown first to clear any identity
    teardown_git_identity(git_dir)
    subprocess.run(
        ["git", "config", "--local", "--unset", "user.name"],
        cwd=str(git_repo),
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "--local", "--unset", "user.email"],
        cwd=str(git_repo),
        capture_output=True,
    )
    identity = read_git_identity(git_dir)
    assert identity["user.name"] is None
    assert identity["user.email"] is None

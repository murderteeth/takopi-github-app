from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from takopi_github_app.backend import BACKEND, GhAppCommand

from .conftest import get_sent_text, make_context


async def test_help():
    ctx, executor = make_context(args=("help",))
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("setup" in t for t in texts)
    assert any("teardown" in t for t in texts)


async def test_no_args_shows_help():
    ctx, executor = make_context(args=())
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("setup" in t for t in texts)


async def test_unknown_subcommand():
    ctx, executor = make_context(args=("foobar",))
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("unknown" in t.lower() for t in texts)


async def test_setup_missing_config():
    ctx, executor = make_context(args=("setup",), plugin_config={})
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("config error" in t.lower() or "missing" in t.lower() for t in texts)


async def test_setup_no_project():
    ctx, executor = make_context(
        args=("setup",),
        plugin_config={"app_id": 1, "installation_id": 2, "private_key_path": "/tmp/k.pem"},
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("config error" in t.lower() or "no project" in t.lower() for t in texts)


async def test_status_missing_config():
    ctx, executor = make_context(args=("status",), plugin_config={})
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("config error" in t.lower() or "missing" in t.lower() for t in texts)


async def test_teardown_no_project():
    ctx, executor = make_context(args=("teardown",))
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("no project" in t.lower() for t in texts)


async def test_whoami_mapped(sample_config):
    ctx, executor = make_context(
        args=("whoami",),
        plugin_config=sample_config,
        sender_id=111222333,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("alice" in t for t in texts)


async def test_whoami_unmapped(sample_config):
    ctx, executor = make_context(
        args=("whoami",),
        plugin_config=sample_config,
        sender_id=999999999,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("not mapped" in t for t in texts)


async def test_adduser_missing_arg():
    ctx, executor = make_context(args=("adduser",))
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("usage" in t.lower() for t in texts)


async def test_adduser_no_sender():
    ctx, executor = make_context(args=("adduser", "bob"), sender_id=None)
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("sender" in t.lower() for t in texts)


async def test_adduser_no_config_path(sample_config):
    ctx, executor = make_context(
        args=("adduser", "bob"),
        plugin_config=sample_config,
        config_path=None,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("config file" in t.lower() for t in texts)


async def test_adduser_success(sample_config, tmp_path):
    config_path = tmp_path / "takopi.toml"
    config_path.write_text(
        '[plugins.ghapp]\napp_id = 123\ninstallation_id = 456\nprivate_key_path = "/tmp/k.pem"\n'
    )
    ctx, executor = make_context(
        args=("adduser", "bob"),
        plugin_config=sample_config,
        config_path=config_path,
        sender_id=111222333,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("mapped" in t.lower() for t in texts)


async def test_run_missing_prompt(sample_config):
    ctx, executor = make_context(
        args=("run",),
        plugin_config=sample_config,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("usage" in t.lower() for t in texts)


async def test_run_missing_config():
    ctx, executor = make_context(
        args=("run", "fix", "the", "bug"),
        plugin_config={},
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("config error" in t.lower() or "missing" in t.lower() for t in texts)


async def test_run_with_coauthor(sample_config):
    ctx, executor = make_context(
        args=("run", "fix", "the", "bug"),
        plugin_config=sample_config,
        sender_id=111222333,
    )

    with patch(
        "takopi_github_app.backend.TokenManager"
    ) as MockTM:
        mock_tm = MockTM.return_value
        mock_tm.get_token = AsyncMock(return_value="ghs_test")

        with patch(
            "takopi_github_app.backend.get_coauthor_line",
            new_callable=AsyncMock,
            return_value="Co-authored-by: Alice <alice@example.com>",
        ):
            await BACKEND.handle(ctx)

    assert len(executor.runs) == 1
    prompt = executor.runs[0].prompt
    assert "Co-authored-by" in prompt
    assert "fix the bug" in prompt


async def test_run_without_coauthor(sample_config):
    ctx, executor = make_context(
        args=("run", "fix", "the", "bug"),
        plugin_config=sample_config,
        sender_id=999999999,
    )

    with patch(
        "takopi_github_app.backend.TokenManager"
    ) as MockTM:
        mock_tm = MockTM.return_value
        mock_tm.get_token = AsyncMock(return_value="ghs_test")

        with patch(
            "takopi_github_app.backend.get_coauthor_line",
            new_callable=AsyncMock,
            return_value=None,
        ):
            await BACKEND.handle(ctx)

    assert len(executor.runs) == 1
    prompt = executor.runs[0].prompt
    assert "Co-authored-by" not in prompt
    assert "fix the bug" in prompt


async def test_setup_full_flow(sample_config, git_repo):
    ctx, executor = make_context(
        args=("setup",),
        plugin_config=sample_config,
        cwd=git_repo,
    )

    with patch(
        "takopi_github_app.backend.fetch_app_slug",
        new_callable=AsyncMock,
        return_value="my-test-bot",
    ):
        with patch(
            "takopi_github_app.backend.TokenManager"
        ) as MockTM:
            mock_tm = MockTM.return_value
            mock_tm.get_token = AsyncMock(return_value="ghs_test_token")
            await BACKEND.handle(ctx)

    texts = get_sent_text(executor)
    assert any("configured" in t.lower() for t in texts)


async def test_status_full_flow(sample_config, git_repo):
    ctx, executor = make_context(
        args=("status",),
        plugin_config=sample_config,
        cwd=git_repo,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    assert any("identity" in t.lower() for t in texts)


async def test_teardown_full_flow(sample_config, git_repo):
    ctx, executor = make_context(
        args=("teardown",),
        plugin_config=sample_config,
        cwd=git_repo,
    )
    await BACKEND.handle(ctx)
    texts = get_sent_text(executor)
    # either "removed" or "no ... found"
    assert len(texts) >= 1

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from takopi.api import CommandContext, MessageRef, RunRequest, TransportRuntime
from takopi.context import RunContext


@pytest.fixture
def sample_pem(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_path = tmp_path / "test-app.pem"
    pem_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return pem_path


@pytest.fixture
def sample_config(sample_pem):
    return {
        "app_id": 123456,
        "private_key_path": str(sample_pem),
        "installation_id": 789012,
        "users": {"111222333": "alice"},
    }


@pytest.fixture
def parsed_config(sample_config):
    from takopi_github_app.config import parse_config

    return parse_config(sample_config)


@pytest.fixture
def git_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    return repo


@dataclass(frozen=True, slots=True)
class FakeMessageRef:
    channel_id: int | str = 123
    message_id: int | str = 456
    raw: Any | None = field(default=None, compare=False, hash=False)
    thread_id: int | str | None = field(default=None, compare=False, hash=False)
    sender_id: int | None = field(default=111222333, compare=False, hash=False)


class FakeRuntime:
    def __init__(self, cwd: Path | None = None):
        self._cwd = cwd

    def default_context_for_chat(self, chat_id):
        if self._cwd is None:
            return None
        return RunContext(project="test")

    def resolve_run_cwd(self, context):
        return self._cwd


class FakeExecutor:
    def __init__(self):
        self.sent: list[tuple[str, Any]] = []
        self.runs: list[RunRequest] = []
        self.send = AsyncMock(side_effect=self._send)
        self.run_one = AsyncMock(side_effect=self._run_one)
        self.run_many = AsyncMock()

    async def _send(self, message, *, reply_to=None, notify=True):
        self.sent.append((str(message), reply_to))
        return None

    async def _run_one(self, request, *, mode="emit"):
        self.runs.append(request)
        return None


def make_context(
    args: tuple[str, ...] = (),
    plugin_config: dict | None = None,
    sender_id: int | None = 111222333,
    config_path: Path | None = None,
    cwd: Path | None = None,
) -> tuple[CommandContext, FakeExecutor]:
    executor = FakeExecutor()
    message = FakeMessageRef(sender_id=sender_id)
    runtime = FakeRuntime(cwd=cwd)
    ctx = CommandContext(
        command="ghapp",
        text="/ghapp " + " ".join(args),
        args_text=" ".join(args),
        args=args,
        message=message,
        reply_to=None,
        reply_text=None,
        config_path=config_path,
        plugin_config=plugin_config or {},
        runtime=runtime,
        executor=executor,
    )
    return ctx, executor


def get_sent_text(executor: FakeExecutor) -> list[str]:
    return [text for text, _ in executor.sent]

from __future__ import annotations

from takopi.api import CommandContext, CommandResult, RunRequest, get_logger

from .auth import TokenManager, fetch_app_slug, write_token_cache
from .config import parse_config
from .gitcfg import (
    check_remote_protocol,
    find_git_dir,
    read_git_identity,
    setup_git_identity,
    teardown_git_identity,
)
from .users import add_user_mapping, get_coauthor_line, lookup_github_username

logger = get_logger(__name__)

HELP_TEXT = """\
**ghapp** — GitHub App identity for git

`/ghapp setup` — configure project with app identity + push credentials
`/ghapp status` — show identity config, token health, user mappings
`/ghapp teardown` — remove app's git config from project
`/ghapp whoami` — show your Telegram-to-GitHub mapping
`/ghapp adduser <github-username>` — map your Telegram account to a GitHub user
`/ghapp run <prompt>` — run an agent with Co-authored-by attribution
`/ghapp help` — show this help\
"""


class GhAppCommand:
    id = "ghapp"
    description = "GitHub App identity for git"

    async def handle(self, ctx: CommandContext) -> CommandResult | None:
        args = ctx.args
        sub = args[0] if args else "help"

        match sub:
            case "setup":
                await self._setup(ctx)
            case "status":
                await self._status(ctx)
            case "teardown":
                await self._teardown(ctx)
            case "whoami":
                await self._whoami(ctx)
            case "adduser":
                await self._adduser(ctx)
            case "run":
                await self._run(ctx)
            case "help":
                await ctx.executor.send(HELP_TEXT, reply_to=ctx.message)
            case _:
                await ctx.executor.send(
                    f"unknown subcommand: `{sub}`\n\n{HELP_TEXT}",
                    reply_to=ctx.message,
                )
        return None

    async def _setup(self, ctx: CommandContext) -> None:
        try:
            config = parse_config(ctx.plugin_config)
        except ValueError as exc:
            await ctx.executor.send(f"config error: {exc}", reply_to=ctx.message)
            return

        run_context = ctx.runtime.default_context_for_chat(ctx.message.channel_id)
        cwd = ctx.runtime.resolve_run_cwd(run_context)
        if cwd is None:
            await ctx.executor.send(
                "no project configured for this chat", reply_to=ctx.message
            )
            return

        git_dir = find_git_dir(cwd)
        if git_dir is None:
            await ctx.executor.send(
                f"not a git repository: {cwd}", reply_to=ctx.message
            )
            return

        await ctx.executor.send("setting up GitHub App identity...", reply_to=ctx.message)

        try:
            app_slug = await fetch_app_slug(config)
        except Exception as exc:
            await ctx.executor.send(
                f"failed to fetch app info: {exc}", reply_to=ctx.message
            )
            return

        actions = setup_git_identity(git_dir, config.app_id, app_slug, config)

        # generate initial token and cache it
        try:
            tm = TokenManager(config)
            token = await tm.get_token()
            write_token_cache(git_dir, token, config)
            actions.append("token cached")
        except Exception as exc:
            actions.append(f"token cache failed: {exc}")

        # check remote protocol
        protocol = check_remote_protocol(cwd)
        warning = ""
        if protocol == "ssh":
            warning = (
                "\n\n**warning:** remote uses SSH — "
                "credential helper only works with HTTPS remotes"
            )

        result = "\n".join(f"  {a}" for a in actions)
        await ctx.executor.send(
            f"GitHub App identity configured:\n{result}{warning}",
            reply_to=ctx.message,
        )

    async def _status(self, ctx: CommandContext) -> None:
        try:
            config = parse_config(ctx.plugin_config)
        except ValueError as exc:
            await ctx.executor.send(f"config error: {exc}", reply_to=ctx.message)
            return

        run_context = ctx.runtime.default_context_for_chat(ctx.message.channel_id)
        cwd = ctx.runtime.resolve_run_cwd(run_context)
        if cwd is None:
            await ctx.executor.send(
                "no project configured for this chat", reply_to=ctx.message
            )
            return

        git_dir = find_git_dir(cwd)
        if git_dir is None:
            await ctx.executor.send(
                f"not a git repository: {cwd}", reply_to=ctx.message
            )
            return

        identity = read_git_identity(git_dir)
        lines = ["**identity:**"]
        for key, value in identity.items():
            lines.append(f"  `{key}` = `{value or '(not set)'}`")

        tm = TokenManager(config)
        info = tm.token_info()
        lines.append(f"\n**token:** {info['status']}")
        if info["status"] == "valid":
            lines.append(f"  expires: {info['expires_at']}")
            lines.append(f"  remaining: {info['remaining_minutes']}min")

        if config.users:
            lines.append("\n**user mappings:**")
            for tid, gh in config.users.items():
                lines.append(f"  {tid} -> {gh}")
        else:
            lines.append("\n**user mappings:** none")

        await ctx.executor.send("\n".join(lines), reply_to=ctx.message)

    async def _teardown(self, ctx: CommandContext) -> None:
        run_context = ctx.runtime.default_context_for_chat(ctx.message.channel_id)
        cwd = ctx.runtime.resolve_run_cwd(run_context)
        if cwd is None:
            await ctx.executor.send(
                "no project configured for this chat", reply_to=ctx.message
            )
            return

        git_dir = find_git_dir(cwd)
        if git_dir is None:
            await ctx.executor.send(
                f"not a git repository: {cwd}", reply_to=ctx.message
            )
            return

        actions = teardown_git_identity(git_dir)
        if actions:
            result = "\n".join(f"  {a}" for a in actions)
            await ctx.executor.send(
                f"GitHub App identity removed:\n{result}", reply_to=ctx.message
            )
        else:
            await ctx.executor.send(
                "no GitHub App identity found to remove", reply_to=ctx.message
            )

    async def _whoami(self, ctx: CommandContext) -> None:
        sender_id = ctx.message.sender_id
        try:
            config = parse_config(ctx.plugin_config)
        except ValueError:
            config = None

        if config:
            username = lookup_github_username(sender_id, config.users)
        else:
            username = None

        if username:
            await ctx.executor.send(
                f"telegram sender `{sender_id}` -> github `{username}`",
                reply_to=ctx.message,
            )
        else:
            await ctx.executor.send(
                f"telegram sender `{sender_id}` is not mapped to a GitHub user\n"
                f"use `/ghapp adduser <github-username>` to add a mapping",
                reply_to=ctx.message,
            )

    async def _adduser(self, ctx: CommandContext) -> None:
        if len(ctx.args) < 2:
            await ctx.executor.send(
                "usage: `/ghapp adduser <github-username>`", reply_to=ctx.message
            )
            return

        sender_id = ctx.message.sender_id
        if sender_id is None:
            await ctx.executor.send(
                "could not determine your sender ID", reply_to=ctx.message
            )
            return

        github_username = ctx.args[1]
        if ctx.config_path is None:
            await ctx.executor.send(
                "no config file path available", reply_to=ctx.message
            )
            return

        add_user_mapping(ctx.config_path, str(sender_id), github_username)
        await ctx.executor.send(
            f"mapped telegram `{sender_id}` -> github `{github_username}`",
            reply_to=ctx.message,
        )

    async def _run(self, ctx: CommandContext) -> None:
        prompt_parts = ctx.args[1:]
        if not prompt_parts:
            await ctx.executor.send(
                "usage: `/ghapp run <prompt>`", reply_to=ctx.message
            )
            return

        prompt = " ".join(prompt_parts)

        try:
            config = parse_config(ctx.plugin_config)
        except ValueError as exc:
            await ctx.executor.send(f"config error: {exc}", reply_to=ctx.message)
            return

        coauthor_line = None
        try:
            tm = TokenManager(config)
            token = await tm.get_token()
            coauthor_line = await get_coauthor_line(
                ctx.message.sender_id, config.users, token
            )
        except Exception:
            pass

        if coauthor_line:
            prompt = (
                f"IMPORTANT: When making git commits, include this trailer in the "
                f"commit message:\n{coauthor_line}\n\n{prompt}"
            )

        await ctx.executor.run_one(RunRequest(prompt=prompt))


BACKEND = GhAppCommand()

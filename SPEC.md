# Add GitHub App identity plugin for takopi

## Description

Build a takopi command plugin (`takopi-github-app`) that gives the bot its own GitHub identity for commits and pushes. In group Telegram chats where multiple users instruct agents, all commits currently use the host machine's git identity. This plugin configures projects to commit as a GitHub App (with its own name, avatar, and `[bot]` badge) and generates installation tokens for push auth. It also maps Telegram users to GitHub usernames for `Co-authored-by` attribution.

## Context

**Current implementation:** Takopi spawns agent CLIs as subprocesses. Each runner has a sealed `env()` method (`src/takopi/runner.py:171`) — there are no plugin hooks to inject environment variables into agent subprocesses. Git commits use whatever identity is in `~/.gitconfig` or the repo's `.git/config`.

**Proposed system:** A command plugin that configures per-project git identity via `.git/config` and installs a credential helper script for push auth. The plugin manages GitHub App JWT signing, installation token generation, and Telegram-to-GitHub user mappings.

**Why git config instead of env vars:** The runner subprocess environment is sealed inside each runner implementation (claude, codex, pi, opencode). There are no middleware hooks or extension points. Per-project `.git/config` works with all runners without modification, and persists across restarts.

**Relevant references:**
- `src/takopi/runner.py` — runner base class, `env()` method at line 171
- `src/takopi/commands.py` — `CommandContext`, `CommandBackend` protocol
- `src/takopi/transport.py:11-18` — `MessageRef` includes `sender_id`
- `l3wi/takopi-tunnel` — reference command plugin implementation
- GitHub Apps docs: JWT auth, installation tokens, bot identity format

## Tasks

### Core: GitHub App authentication module

- Implement JWT signing from App ID + private key (RS256, 10-minute expiry per GitHub spec)
- Implement installation token generation via `POST /app/installations/{id}/access_tokens`
- Token caching with automatic refresh before expiry (tokens last 1 hour)
- Use `httpx` for HTTP (already a takopi dependency)

### Core: Git identity configuration

- `/ghapp setup` command: configure a project's `.git/config` with:
  - `user.name = "{app-slug}[bot]"`
  - `user.email = "{app-id}+{app-slug}[bot]@users.noreply.github.com"`
  - `credential.helper = /path/to/takopi-ghapp-credential-helper`
- Write a credential helper script that outputs `username=x-access-token` and `password={installation-token}` in git credential protocol format
- The credential helper should call back into the plugin's token cache (e.g. via a small HTTP server on localhost, or by reading a cached token file)
- `/ghapp status` command: show current config for a project (identity, token expiry, user mappings)
- `/ghapp teardown` command: remove the app's git config entries from a project

### Core: Plugin configuration

- Config stored under `[plugins.ghapp]` in `takopi.toml`:
  ```toml
  [plugins.ghapp]
  app_id = 123456
  private_key_path = "~/.config/takopi/github-app.pem"
  installation_id = 789012

  [plugins.ghapp.users]
  # telegram_user_id = "github-username"
  123456789 = "alice"
  987654321 = "bob"
  ```
- Validate config on load, surface clear errors for missing/invalid fields

### User attribution via Co-authored-by

- When a mapped Telegram user triggers a run via `/ghapp run <prompt>`, prepend a system instruction to the prompt asking the agent to include `Co-authored-by: Name <email>` in any commits
- Look up GitHub username from `ctx.message.sender_id` using the `[plugins.ghapp.users]` mapping
- Fetch the user's public name/email from the GitHub API (cache it)
- `/ghapp whoami` command: show the current user's mapping
- `/ghapp adduser` command: add a Telegram-to-GitHub mapping for the current sender

### Testing

Tests follow the patterns established by takopi (`tests/test_command_registry.py`, `tests/test_git_utils.py`) and the `takopi-tunnel` plugin (`tests/test_commands.py`, `tests/test_integration.py`).

#### Unit tests (no external dependencies)

- **JWT generation** — given an app ID + PEM key, assert correct headers (`alg: RS256`, `typ: JWT`), claims (`iss: app_id`, `iat`, `exp` within 10 min), and valid signature
- **Installation token caching** — mock the GitHub API, verify tokens are cached, verify refresh triggers when token is expired, verify concurrent callers don't race
- **Credential helper output** — assert correct git credential protocol format (`protocol=https\nhost=github.com\nusername=x-access-token\npassword=<token>\n`)
- **Config parsing** — valid config loads cleanly, missing `app_id` raises, missing PEM file raises with clear message, user mappings parse correctly
- **Git config manipulation** — given a fake `.git/config`, verify `setup` writes the right entries, `teardown` removes only the plugin's entries, idempotent re-setup doesn't duplicate
- **User mapping** — Telegram `sender_id` resolves to GitHub username, unknown sender returns None

#### Command handler tests (fake takopi context)

Use `FakeCommandContext` / `FakeMessageRef` dataclasses with `AsyncMock` executor, matching the `takopi-tunnel` pattern:

- `/ghapp setup` — mock git config writes, verify correct executor.send response
- `/ghapp status` — verify output includes identity, token health, user list
- `/ghapp teardown` — verify cleanup and response
- `/ghapp whoami` — with mapped sender_id returns GitHub username, unmapped returns "not mapped"
- `/ghapp adduser <github-username>` — verify config file is updated
- `/ghapp run <prompt>` — verify Co-authored-by instruction is prepended to prompt, verify `executor.run_one()` is called
- Unknown subcommand — shows help
- Missing config — clear error message

#### Integration tests (real git, skipped if unavailable)

Use `pytest.mark.skipif` and `tmp_path` for real git repos:

- Create a temp git repo, run setup, verify `git config user.name` and `git config user.email` return the app identity
- Make a commit in the configured repo, verify `git log` shows the app as author
- Run teardown, verify git config entries are removed
- Credential helper script is executable and produces valid output when called with a cached token file

#### Test fixtures

```python
@pytest.fixture
def sample_pem(tmp_path):
    """Generate a throwaway RSA key for testing."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_path = tmp_path / "test-app.pem"
    pem_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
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
def git_repo(tmp_path):
    """Create a real git repo for integration tests."""
    subprocess.run(["git", "init", str(tmp_path / "repo")], check=True)
    return tmp_path / "repo"
```

#### Out of scope for tests

- Real GitHub API auth (secret management problem, not a unit test)
- Takopi plugin discovery (already covered by `test_command_registry.py` and `test_plugins.py`)
- Agent actually adding Co-authored-by trailers (agent behavior, best-effort by design)

### README

Include a `README.md` with the following content:

````markdown
# takopi-github-app

A [takopi](https://takopi.dev) plugin that gives your bot its own GitHub identity. Commits show up with the app's name, avatar, and `[bot]` badge instead of the host machine's git user. Supports push auth via installation tokens and per-user `Co-authored-by` attribution.

## Requirements

- [takopi](https://takopi.dev) >= 0.14
- A GitHub App (free to create)

## Create a GitHub App

1. Go to **GitHub Settings > Developer settings > GitHub Apps > New GitHub App**
2. Fill in:
   - **Name:** whatever you want the bot to be called (this shows on commits)
   - **Homepage URL:** anything (e.g. your repo URL)
   - **Webhook:** uncheck "Active" (not needed)
   - **Permissions > Repository > Contents:** Read and write
3. Click **Create GitHub App**
4. Note the **App ID** from the app's settings page
5. Note the **app slug** from the URL (e.g. `github.com/settings/apps/<app-slug>`)
6. Under **Private keys**, click **Generate a private key** — save the `.pem` file somewhere safe (e.g. `~/.config/takopi/github-app.pem`)
7. Click **Install App** in the sidebar, install it on the repos you want the bot to push to — note the **Installation ID** from the URL (`/installations/<id>`)

## Install

```sh
uv pip install takopi-github-app
```

## Configure

Add to your `takopi.toml`:

```toml
[plugins.ghapp]
app_id = 123456
private_key_path = "~/.config/takopi/github-app.pem"
installation_id = 789012
```

Optionally map Telegram users to GitHub usernames for Co-authored-by attribution:

```toml
[plugins.ghapp.users]
# telegram_user_id = "github-username"
123456789 = "alice"
987654321 = "bob"
```

You can find your Telegram user ID by sending `/ghapp whoami` to the bot (it will show your ID even if unmapped).

## Usage

### Set up a project

In Telegram, send:

```
/ghapp setup
```

This configures the current project's git to commit as the GitHub App and use installation tokens for pushes. Run this once per project.

### Run with attribution

```
/ghapp run fix the login bug
```

If your Telegram account is mapped to a GitHub username, the agent will be asked to include `Co-authored-by` in its commits.

### Other commands

| Command | Description |
|---------|-------------|
| `/ghapp setup` | Configure project with app identity + push credentials |
| `/ghapp status` | Show identity config, token health, user mappings |
| `/ghapp teardown` | Remove app's git config from project |
| `/ghapp whoami` | Show your Telegram-to-GitHub mapping |
| `/ghapp adduser <github-username>` | Map your Telegram account to a GitHub user |
| `/ghapp run <prompt>` | Run an agent with Co-authored-by attribution |
| `/ghapp help` | Show help |

## How it works

Since takopi's runner subprocess environment is sealed (no plugin hooks), this plugin works through git's own config system:

- **Identity:** Writes `user.name` and `user.email` to the project's `.git/config`
- **Push auth:** Installs a git credential helper that returns auto-refreshing GitHub App installation tokens
- **Attribution:** Prepends a Co-authored-by instruction to the agent prompt

This means it works with all engine backends (claude, codex, opencode, pi) without any engine-specific code.

## Notes

- Only works with HTTPS git remotes. If your project uses SSH remotes, the credential helper won't apply — `/ghapp setup` will warn you.
- Co-authored-by attribution is best-effort — it relies on the agent following the prompt instruction. The app identity on commits is always reliable.
- Keep your `.pem` file outside of any git repo.
````

### Package structure

- Separate repo: `takopi-github-app`
- Entrypoint: `[project.entry-points."takopi.command_backends"]` with `ghapp = "takopi_github_app.backend:BACKEND"`
- Dependency: `takopi>=0.14`, `httpx`, `PyJWT` (or manual JWT with `cryptography`)

## Acceptance Criteria

- [ ] `/ghapp setup` configures a project so all agent commits show the GitHub App's identity and `[bot]` badge on GitHub
- [ ] Agents can push to repos where the GitHub App is installed, using auto-refreshing installation tokens
- [ ] Mapped Telegram users get `Co-authored-by` attribution on commits
- [ ] Unknown Telegram users (no mapping) still work — commits just show the app identity without Co-authored-by
- [ ] `/ghapp status` shows identity config, token health, and user mappings
- [ ] `/ghapp teardown` cleanly removes all git config changes
- [ ] Works with all four engine backends (claude, codex, opencode, pi) without engine-specific code
- [ ] Tests cover JWT generation, token refresh, credential helper protocol, and config validation

## Technical Notes

- **Credential helper approach:** The simplest credential helper writes a token file that the helper script reads. A localhost HTTP approach is more robust for concurrent runs but adds complexity. Start with the file-based approach.
- **Token refresh:** Installation tokens expire after 1 hour. The credential helper should check freshness and regenerate if needed. This means the helper needs access to the app's private key.
- **Private key security:** The PEM file path should be outside the project directory. Warn if it's inside a git repo.
- **No runner modification needed:** This design works entirely through git's own config system, so it's compatible with any current or future takopi engine backend.
- **Co-authored-by limitation:** This relies on the agent following the prompt instruction to add the trailer. It's best-effort — some agents may not consistently do it. The git identity (the app) is always reliable.
- **HTTPS only:** Installation tokens work with HTTPS git remotes. If a project uses SSH remotes, the credential helper won't apply. The setup command should check and warn.

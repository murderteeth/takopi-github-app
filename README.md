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
   - **Permissions > Repository > Issues:** Read and write
   - **Permissions > Repository > Pull requests:** Read and write
   - **Permissions > Repository > Workflows:** Read and write
3. Click **Create GitHub App**
4. Note the **App ID** from the app's settings page
5. Note the **app slug** from the URL (e.g. `github.com/settings/apps/<app-slug>`)
6. Under **Private keys**, click **Generate a private key** — save the `.pem` file somewhere safe (e.g. `~/.config/takopi/github-app.pem`)
7. Click **Install App** in the sidebar, install it on the repos you want the bot to push to — note the **Installation ID** from the URL (`/installations/<id>`)

## Install

From your takopi project directory:

```sh
uv pip install path/to/takopi-github-app
```

For development, use an editable install so code changes take effect without reinstalling:

```sh
uv pip install -e path/to/takopi-github-app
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
- Branch protection rules apply to GitHub Apps the same as users. The bot cannot push to or merge into protected branches unless explicitly added to the branch's allow list.
- Keep your `.pem` file outside of any git repo.

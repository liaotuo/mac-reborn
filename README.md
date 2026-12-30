# mac-reborn

**Language:** English | [中文文档](README_zh.md)

A **zero-dependency** macOS environment scanner (Python 3.9+ standard library only) that turns your current Mac into a clean, **AI-Agent-executable bootstrap blueprint**.

Instead of burning hundreds of gigabytes backing up reinstallable apps, SDKs, `node_modules`, and caches in Time Machine — or maintaining brittle shell scripts that rot in 3 months — `mac-reborn` scans your Mac read-only and generates a structured blueprint so **any coding Agent on a brand-new Mac** (Claude Code, Codex, Antigravity, T3 Code, Gemini, etc.) can rebuild your environment step by step.

## Why Agent-Executable Blueprints?

- **Tiny storage footprint:** A few kilobytes of Markdown + JSON + `Brewfile` instead of 300+ GB full-disk backups.
- **Resilient to drift:** Traditional `setup.sh` scripts break when Homebrew renames a cask or macOS shifts a path. An AI Agent reads `BOOTSTRAP.md`, adapts to minor changes, skips already-installed items, and verifies each step.
- **Clean fresh starts:** On a new Mac, you get a clean OS without dragging years of `~/Library` residue along.
- **Privacy & zero-secret guarantee:** `mac-reborn` **never reads or exports secret contents** (`.ssh/id_*`, `.env`, keystores, cloud tokens). It scrubs credentials from Git URLs and LaunchAgents, and outputs a path-only `SECRETS_CHECKLIST.md` so you migrate secrets safely via a password manager or `age` archive.

## Architecture

```text
Existing Mac (read-only scan)
  └─ python3 -m mac_reborn scan -o ~/private-repo/mac-blueprint
       ├─ manifest.json          # Complete structured snapshot (for diffing & tooling)
       ├─ Brewfile               # Ready for `brew bundle`
       ├─ repos.json             # Workspace Git repos + dirty/unpushed warnings
       ├─ BOOTSTRAP.md           # Phased, idempotent runbook for an AI Agent
       ├─ PROMPT.md              # Ready-to-copy EN/ZH prompt to paste into your new Mac's Agent
       ├─ SECRETS_CHECKLIST.md   # Path-only inventory of keys/.env/certs (NEVER contents)
       ├─ verify.sh              # Executable post-rebuild verification script
       └─ configs/               # Sanitized dotfiles, small user scripts & custom LaunchAgents (secrets auto-redacted)

Brand-New Mac
  └─ Install your preferred AI Agent + unlock secrets once
       └─ Hand it `BOOTSTRAP.md` (with `skills/mac-reborn/SKILL.md`)
            ├─ Pauses at [HUMAN CHECKPOINT] (Apple ID / TCC / secrets unlock)
            ├─ Installs Brewfile, runtimes, clones repos, rebuilds dotfiles & skills symlinks
            └─ Runs `bash verify.sh` and reports PASS / WARN / FAIL
```

## Example Output

Browse a complete, synthetic sample blueprint in [`examples/sample-blueprint/`](examples/sample-blueprint/) — including [`BOOTSTRAP.md`](examples/sample-blueprint/BOOTSTRAP.md), [`PROMPT.md`](examples/sample-blueprint/PROMPT.md), [`SECRETS_CHECKLIST.md`](examples/sample-blueprint/SECRETS_CHECKLIST.md), and [`verify.sh`](examples/sample-blueprint/verify.sh).

## Quick Start (macOS)

Requires **Python 3.9+** (standard library only — works out of the box with macOS Xcode Command Line Tools).

```bash
git clone https://github.com/liaotuo/mac-reborn.git
cd mac-reborn

# Scan your Mac into a PRIVATE folder (never commit personal output to a public repo!)
python3 -m mac_reborn scan -o ~/mac-blueprint
```

Optional: install as a local CLI command (editable, still zero third-party deps):

```bash
pip3 install --no-build-isolation --no-deps -e .
mac-reborn scan -o ~/mac-blueprint
```

### Scan Specific Workspaces

By default, `mac-reborn` looks for Git repositories and `.env` / signing file inventories in `~/Workspace`, `~/Code`, `~/Projects`, `~/Developer`, `~/src`, and `~/repos`. You can specify custom roots:

```bash
python3 -m mac_reborn scan -w ~/Workspace -w ~/SideProjects -o ~/mac-blueprint
```

### Track Environment Drift Over Time

Re-run `scan` weekly (manually or via a scheduled task) and compare two snapshots:

```bash
python3 -m mac_reborn diff ~/mac-blueprint-old/manifest.json ~/mac-blueprint/manifest.json
```

## What Gets Scanned (and What Does Not)

| Category | Scanned (Read-Only) | Excluded / Never Stored |
|---|---|---|
| **System** | macOS version, chip/arch, memory, Rosetta 2, Xcode/CLT path, shell, global Git name/email | System binaries, `/System`, caches |
| **Packages & Apps** | Homebrew taps, leaf formulae, casks (`Brewfile`), `mas` apps, `/Applications` bundle IDs, Sparkle feed URLs & Spotlight usage tiers (`active` / `occasional` / `stale >90d`) | App binary payloads (tens of GB) |
| **Runtimes & SDKs** | Node (`fnm`/`nvm`/`volta`), npm/pnpm/yarn/bun & global npm packages, Python (`uv`/`pipx`/`pyenv`), Go, Rust (`rustup`), Ruby, Java, multi-dir Android SDK/AVD names, OrbStack/Colima/Docker | `node_modules`, `.gradle`, `.npm`, `.cache`, `DerivedData`, AVD disk images |
| **AI & Editors** | MCP servers (Claude Code, Codex, Gemini, Antigravity, Cursor, VS Code), sanitized `CLAUDE.md`/`AGENTS.md`/`rules/*.md`/settings, VS Code/Cursor extensions, Ghostty/Starship/WezTerm configs | Session databases, API keys, chat history |
| **Proxy & Clash Rules** | Clash Verge Rev / Mihomo / ClashX `dns_config.yaml`, `Merge.yaml`, `Script.js`, custom `rules`/`groups`, and extracted `rules:`/`rule-providers:` from local profiles | Subscription URLs & `proxies:` server credentials/UUIDs (listed in `SECRETS_CHECKLIST.md` only) |
| **Network & Fonts** | Sanitized `~/.ssh/config` host aliases, custom `/etc/hosts` entries, `~/Library/Fonts` family names | Private SSH keys |
| **Workspaces** | Git repo paths (including nested workspace repos), scrubbed remote URLs, branch, linked worktree status, dirty/unpushed backup alerts | File contents, build outputs, `node_modules` |
| **Dotfiles & LaunchAgents** | Sanitized dotfiles, small text scripts (`~/bin`, `~/scripts`, `~/.local/bin`), AI skills symlinks, sanitized custom `~/Library/LaunchAgents` | Binary tools, `.npmrc`/`.netrc`, browser caches |
| **Secrets** | **Paths & filenames ONLY** (`~/.ssh`, `~/.kube`, `~/.aliyun`, `~/.aws`, workspace `.env*`, `.p12`/`.keystore`/`.pem`, Clash subscriptions) | **Secret file contents are NEVER read or written** |

### Customize with `.mac-reborn.yml` (Optional)

Create `~/.config/mac-reborn.yml` (or pass `-c <path>`) to export extra configs, drop obsolete apps/scripts, or add post-clone setup hooks:

```yaml
extra_configs:
  - ~/.config/git/ignore
ignore_apps:
  - OldUnusedApp.app
ignore_scripts:
  - legacy-backup.sh
ignore_launch_agents:
  - com.old.daemon
post_steps:
  - repo: ~/Workspace/gemini-host-bridge
    command: bash install.sh
    note: Register LaunchAgent daemon
```

### Audit Your Blueprint Before Committing

Run a built-in security & hygiene audit (checks for leaked tokens, private keys, Clash proxy secrets, forbidden files, and trailing whitespace):

```bash
python3 -m mac_reborn audit ~/mac-blueprint --strict
```

## Built-in Agent Skill

This repository includes an Agent Skill at [`skills/mac-reborn/SKILL.md`](skills/mac-reborn/SKILL.md) compatible with Claude Code, Codex, Antigravity, Gemini, and T3 Code.

Link it into your agent's skills directory:

```bash
ln -sfn "$(pwd)/skills/mac-reborn" ~/.claude/skills/mac-reborn
```

On a brand-new Mac, point your Agent at your private blueprint folder and say:
> "Follow `BOOTSTRAP.md` to rebuild my Mac environment."

## Security Model

1. **Strictly read-only scanner:** `scan` never mutates your Mac.
2. **No secret exfiltration:** `secrets.py` never calls `open()` or `read_text()` on any credential, `.env`, or certificate file.
3. **Automatic redaction:** Embedded HTTP(S) credentials in Git remotes (`https://user:token@host/...`) and sensitive keys in `LaunchAgents` (`EnvironmentVariables` / CLI flags) are stripped automatically.
4. **Portable paths:** Paths under `$HOME` are normalized to `~` / `$HOME` so you can rebuild even if your new Mac uses a different username.
5. **Keep outputs private:** Your generated blueprint still reveals your installed apps and private repo names/URLs — store it in a **private Git repo** or encrypted drive, never in a public repository.

## Development & Tests

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

## License

MIT — see [LICENSE](LICENSE).

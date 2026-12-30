---
name: mac-reborn
description: Scan a macOS development environment into an AI-Agent-executable bootstrap blueprint (`BOOTSTRAP.md`, `Brewfile`, `manifest.json`, `SECRETS_CHECKLIST.md`, `verify.sh`), or execute an existing blueprint on a brand-new Mac with strict human checkpoints and verification.
---

# mac-reborn Skill

Use this skill in two modes:

1. **Snapshot mode (existing Mac):** Scan the machine read-only and refresh the user's private bootstrap blueprint.
2. **Reborn mode (new Mac):** Read a generated `BOOTSTRAP.md` + `Brewfile` + `repos.json` and rebuild the development environment idempotently.

## Mode 1: Snapshot an Existing Mac

1. Confirm where the user stores their **private** blueprint (for example, a private Git repo or personal knowledge vault — **never** inside a public repository).
2. Run the read-only scanner:
   ```bash
   python3 -m mac_reborn scan -o <private-blueprint-dir>
   ```
   Pass `-w <dir>` (repeatable) if the user's repositories live outside standard roots (`~/Workspace`, `~/Code`, `~/Projects`, `~/Developer`).
3. Run `python3 -m mac_reborn audit <private-blueprint-dir> --strict` to verify zero leaked tokens, Clash proxy credentials, or trailing whitespace.
4. If an older `manifest.json` exists, run `python3 -m mac_reborn diff <old> <new>` and summarize what changed.
5. Highlight any repositories flagged under `attention_needed` (uncommitted files, unpushed commits, or local-only repos without a remote).
6. Remind the user that `SECRETS_CHECKLIST.md` only lists file paths and Clash subscription/node names and never contains credentials.

## Mode 2: Rebuild on a Fresh Mac

When given a blueprint directory containing `BOOTSTRAP.md`:

1. **Read `BOOTSTRAP.md` and `manifest.json` first.** Do not improvise or install everything blindly — present a brief phase overview to the user.
2. **Strictly honor `[HUMAN CHECKPOINT]` blocks:**
   - Pause and ask the user for Apple ID sign-in, macOS TCC permissions, `sudo`, 2FA logins, or decrypting their secrets bundle (`SECRETS_CHECKLIST.md`).
   - Never fabricate or search for passwords, API keys, or private keys.
3. **Execute phase by phase, idempotently:**
   - Skip packages, runtimes, apps, repositories, and symlinks that already exist.
   - Before installing manual/direct-download apps or enabling old `LaunchAgents`, ask the user which ones they still want on the new machine (a fresh Mac is an opportunity to drop obsolete tools).
   - When restoring sanitized files from `./configs/`, inspect any `<REDACTED>` placeholders with the user and expand `$HOME` to the new user's home directory inside `.plist` files before running `launchctl bootstrap`.
   - Never copy raw binary caches (`node_modules`, `DerivedData`, `android-sdk` binaries) — reinstall cleanly via package managers and SDK tools.
4. **Verify before finishing:**
   - Run `bash verify.sh` in the blueprint directory.
   - Report PASS / WARN / FAIL counts and fix or clearly document any remaining items.

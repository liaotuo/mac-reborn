from __future__ import annotations

from typing import Any


def render_prompt_md(manifest: dict[str, Any]) -> str:
    """Render ready-to-copy prompts (EN & ZH) for an AI Agent on a brand-new Mac."""
    pkgs = manifest.get("packages", {})
    brew = pkgs.get("homebrew", {})
    repos = manifest.get("repos", {})
    exported = manifest.get("exported_configs", [])
    skills_count = len(manifest.get("dotfiles", {}).get("skills_symlinks", []))
    mcp_count = len(manifest.get("ai_and_editors", {}).get("mcp_servers", []))
    clash_detected = manifest.get("clash", {}).get("detected", False)

    summary_en = (
        f"{len(brew.get('formulae_leaves', []))} brew formulae, "
        f"{len(brew.get('casks', []))} casks, "
        f"{len(pkgs.get('applications', []))} apps, "
        f"{repos.get('count', 0)} git repos, "
        f"{len(exported)} sanitized configs, "
        f"{mcp_count} MCP servers, "
        f"{skills_count} skills symlinks"
        + (", Clash rules" if clash_detected else "")
    )
    summary_zh = (
        f"{len(brew.get('formulae_leaves', []))} 个 Brew 工具、"
        f"{len(brew.get('casks', []))} 个 Cask、"
        f"{len(pkgs.get('applications', []))} 个应用、"
        f"{repos.get('count', 0)} 个 Git 仓库、"
        f"{len(exported)} 份脱敏配置、"
        f"{mcp_count} 个 MCP 服务、"
        f"{skills_count} 条 Skills 软链"
        + ("、Clash 分流规则" if clash_detected else "")
    )

    return f"""# Agent Rebuild Prompt (Copy & Paste on Your New Mac)

> Blueprint summary: {summary_en}
> 蓝图摘要：{summary_zh}

On a brand-new Mac, open your preferred AI coding Agent inside this blueprint directory and paste either prompt below.

---

## 中文提示词（直接复制发给新 Mac 上的 Agent）

```text
请根据当前目录下的 mac-reborn 装机蓝图，在这台新 Mac 上从 0 开始帮我搭建开发环境：

1. 先通读 `BOOTSTRAP.md`、`manifest.json`、`Brewfile`、`repos.json`、`SECRETS_CHECKLIST.md` 和 `configs/` 目录；如果存在 `./reborn-progress.json`，先读取它从上次中断处继续，否则给我一份简短的分阶段执行计划再动手。
2. 严格幂等执行，并每完成一个阶段更新 `./reborn-progress.json`（方便重启或重开会话后续装）；如果存在 Phase 0.5（Clash 代理），优先拉起代理并配置临时终端代理环境变量，再跑 Homebrew 与 Git 克隆。
3. 遇到 `[HUMAN CHECKPOINT]` 必须停下来等我操作（例如 Apple ID 登录、macOS 系统权限授权、sudo 密码、各类账号登录/2FA、或由我手动把 `SECRETS_CHECKLIST.md` 里列出的密钥/`.env`/Clash 订阅放到位），不要猜测或伪造任何凭据。
4. 安装非 Homebrew 的手工下载 App、超过 90 天未使用的低频 App、或启用 `configs/launchagents/` 里的自启服务前（特别留意带 ⚠️ 依赖检查提醒的服务），先列出清单让我勾选确认，帮我顺便淘汰旧机器上不再需要的东西。
5. 恢复 `configs/` 里的脱敏配置（含 dotfiles、AI 规则 `configs/ai/`、SSH 别名 `configs/ssh/config`、Clash 自定义规则/脚本 `configs/clash/` 和用户脚本）时，凡是包含 `<REDACTED>` 的行提醒我补齐；`.plist` 中的 `$HOME` 替换为当前新机的真实主目录路径后再加载。
6. 每完一阶段运行 `bash ./verify.sh --phase <阶段号>`，全部完成后运行 `bash ./verify.sh`，汇报 PASS / WARN / FAIL 明细并协助修复剩余缺项。
```

---

## English Prompt (Copy & Paste to Your New Mac Agent)

```text
Rebuild my macOS development environment from scratch using the `mac-reborn` blueprint in this directory:

1. Read `BOOTSTRAP.md`, `manifest.json`, `Brewfile`, `repos.json`, `SECRETS_CHECKLIST.md`, and `configs/` first. If `./reborn-progress.json` already exists, resume from where it left off; otherwise present a concise phase-by-phase plan first.
2. Execute idempotently and update `./reborn-progress.json` after each phase so reboots or new sessions resume seamlessly. If Phase 0.5 (Proxy / Clash) is present, bring it up before Phase 1 (Homebrew / Git clones).
3. Pause at every `[HUMAN CHECKPOINT]` (Apple ID, macOS privacy/TCC permissions, `sudo`, account logins/2FA, and manually restoring keys, `.env` files, or Clash subscriptions listed in `SECRETS_CHECKLIST.md`). Never guess or fabricate credentials.
4. Before installing manual/direct-download apps, rarely used (>90d) apps, or enabling custom LaunchAgents from `configs/launchagents/` (especially any flagged with ⚠️ dependency warnings), show me the list so I can drop anything I no longer need.
5. When restoring sanitized files from `configs/` (dotfiles, AI configs under `configs/ai/`, SSH aliases under `configs/ssh/config`, Clash custom rules/scripts under `configs/clash/`, and scripts), flag any `<REDACTED>` placeholders for me to fill in, and expand `$HOME` to my actual home directory in `.plist` files before loading them.
6. Run `bash ./verify.sh --phase <N>` after each phase and `bash ./verify.sh` at the end, reporting PASS / WARN / FAIL counts and fixing or documenting any remaining gaps.
```
"""

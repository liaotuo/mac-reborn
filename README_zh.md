# mac-reborn

**语言:** [English](README.md) | 中文文档

一个**零第三方依赖**的 macOS 环境扫描工具（仅使用 Python 3.9+ 标准库），只读扫描你的当前 Mac，生成一份**可由 AI Agent 全自动执行的装机蓝图**。

与其用 Time Machine 花几百 GB 反复备份随时可重装的软件、SDK、`node_modules` 和缓存——或者手写三个月就过期的 `setup.sh`——不如用 `mac-reborn` 把你的开发环境提炼成一份几十 KB 的声明式清单。换新 Mac 时，只要装好任意一个编码 Agent（Claude Code、Codex、Antigravity、T3 Code 等），把蓝图交给它即可自动重建环境。

## 为什么用「Agent 可执行蓝图」？

- **几乎零存储占用**：几十 KB 的 Markdown + JSON + `Brewfile`，替代 300+ GB 全盘备份。
- **不怕脚本腐烂**：传统装机脚本容易因为 Homebrew 改名、macOS 路径调整、交互弹窗而中断；AI Agent 阅读 `BOOTSTRAP.md` 时可以幂等跳过已装项、适配小变化、逐步验收。
- **换机更干净**：在新 Mac 上干净重建核心环境，不会把旧机器 `~/Library` 里几年积攒的垃圾残留一起迁过去。
- **隐私与零密钥泄露保证**：`mac-reborn` **绝不读取或导出任何密钥内容**（`.ssh/id_*`、`.env`、签名证书、云凭据），自动脱敏 Git URL 和 LaunchAgents 中的敏感参数，只产出“路径级”的 `SECRETS_CHECKLIST.md`，配合密码管理器或 `age` 加密包安全迁移。

## 工作流

```text
当前 Mac（只读扫描）
  └─ python3 -m mac_reborn scan -o ~/private-repo/mac-blueprint
       ├─ manifest.json          # 完整结构化快照（支持后续 diff 追踪漂移）
       ├─ Brewfile               # 可直接运行 `brew bundle`
       ├─ repos.json             # 工作区 Git 仓库清单 + 未提交/未推送风险提醒
       ├─ BOOTSTRAP.md           # 给 AI Agent 的分阶段、幂等装机指令书
       ├─ PROMPT.md              # 开箱即用的中/英文提示词，换新 Mac 直接复制发给 Agent
       ├─ SECRETS_CHECKLIST.md   # 敏感文件“路径清单”（绝不含内容）+ 迁移提醒
       ├─ verify.sh              # 可执行验收脚本，检查所有工具/App/仓库/软链是否就位
       └─ configs/               # 自动脱敏后的 dotfiles、小体积用户脚本与自定义 LaunchAgents（敏感字段自动替换为 <REDACTED>）

全新 Mac（自动重建）
  └─ 装好一个 AI Agent + 人工解锁一次密钥包
       └─ 把 `BOOTSTRAP.md` 交给 Agent（可配合 `skills/mac-reborn/SKILL.md`）
            ├─ 在 [HUMAN CHECKPOINT] 自动停下等待你确认（Apple ID / TCC 权限 / 密钥解锁）
            ├─ 自动装 Brewfile、运行时、克隆工作区仓库、重建 dotfiles 与 Skills 软链
            └─ 运行 `bash verify.sh` 输出 PASS / WARN / FAIL 验收报告
```

## 产出示例

可直接查看脱敏示例蓝图 [`examples/sample-blueprint/`](examples/sample-blueprint/)，包含 [`BOOTSTRAP.md`](examples/sample-blueprint/BOOTSTRAP.md)、[`PROMPT.md`](examples/sample-blueprint/PROMPT.md)、[`SECRETS_CHECKLIST.md`](examples/sample-blueprint/SECRETS_CHECKLIST.md) 与 [`verify.sh`](examples/sample-blueprint/verify.sh)。

## 快速开始（macOS）

仅需 **Python 3.9+**（系统自带 Xcode CLT 的 Python 即可直接运行，无需安装任何 pip 依赖）。

```bash
git clone https://github.com/liaotuo/mac-reborn.git
cd mac-reborn

# 只读扫描本机，输出到你自己的【私有目录】（切勿提交到公开仓库！）
python3 -m mac_reborn scan -o ~/mac-blueprint
```

指定自定义工作区目录（默认自动扫描 `~/Workspace`、`~/Code`、`~/Projects`、`~/Developer`、`~/src`、`~/repos`）：

```bash
python3 -m mac_reborn scan -w ~/Workspace -w ~/SideProjects -o ~/mac-blueprint
```

对比两次快照，防止清单随时间过时（建议每周自动或手动刷新一次）：

```bash
python3 -m mac_reborn diff ~/mac-blueprint-old/manifest.json ~/mac-blueprint/manifest.json
```

## 扫描范围与边界

| 类别 | 会扫描（只读） | 绝不备份 / 自动跳过 |
|---|---|---|
| **系统基线** | macOS 版本、芯片架构、内存、Rosetta 2、Xcode/CLT、Shell、全局 Git 配置 | 系统文件、缓存 |
| **软件与包** | Homebrew taps、leaf formulae、casks（`Brewfile`）、`mas` 应用、`/Applications` 清单、更新源与 Spotlight 最近使用分级（活跃 / 超过 90 天未用） | 几十 GB 软件本体二进制 |
| **运行时与 SDK** | Node（`fnm`/`nvm`/`volta` + 全局 npm 包）、Python（`uv`/`pipx`/`pyenv`）、Go、Rust、Ruby、Java、多目录 Android SDK/AVD 名称、OrbStack/Docker | `node_modules`、`.gradle`、`.npm`、`.cache`、`DerivedData`、AVD 镜像 |
| **AI 工具与编辑器** | MCP 服务清单（Claude Code / Codex / Gemini / Antigravity / Cursor / VS Code）、脱敏 `CLAUDE.md`/`AGENTS.md`/`rules/*.md`/设置、VS Code/Cursor 扩展、终端配置 | 会话数据库、API Key、聊天记录 |
| **代理与 Clash 规则** | Clash Verge Rev / Mihomo / ClashX 的 `dns_config.yaml`、`Merge.yaml`、`Script.js`、自定义 `rules`/`groups`，以及从本地配置中剥离节点后提取的纯 `rules:`/`rule-providers:` | 订阅链接、`proxies:` 节点密码/UUID/私钥（仅记入 `SECRETS_CHECKLIST.md` 提醒手工重导） |
| **网络与字体** | 脱敏 `~/.ssh/config` 主机别名、自定义 `/etc/hosts`、`~/Library/Fonts` 字体族清单 | SSH 私钥 |
| **代码工作区** | Git 仓库路径（含嵌套多仓库工作区）、脱敏后的 remote URL、分支、worktree 状态、未提交/未推送预警 | 源码本体、构建产物、`node_modules` |
| **配置与自启** | 脱敏 dotfiles、小体积用户脚本、AI Skills 软链、脱敏非厂商 `LaunchAgents` | 二进制工具、`.npmrc`/`.netrc`、浏览器缓存 |
| **敏感与凭据** | **仅记录路径与文件名**（`~/.ssh`、`~/.kube`、`~/.aliyun`、工作区 `.env*`、`.p12`/`.keystore`、Clash 订阅配置） | **绝不打开或读取任何密钥文件内容** |

### 可选自定义规则（`~/.config/mac-reborn.yml`）

创建 `~/.config/mac-reborn.yml`（或传入 `-c <路径>`），可额外导出自定义配置、屏蔽旧脚本/旧 App，或登记仓库克隆后的装配命令：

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
    note: 注册 LaunchAgent 守护进程
```

提交前运行内置安全与规范审计（检测 Token、私钥、Clash 节点凭据残留与尾随空格）：

```bash
python3 -m mac_reborn audit ~/mac-blueprint --strict
```

## 内置 Agent Skill

仓库自带通用 Agent Skill：[`skills/mac-reborn/SKILL.md`](skills/mac-reborn/SKILL.md)，支持 Claude Code、Codex、Antigravity、Gemini、T3 Code。

链接到你的 Agent Skills 目录后，在新 Mac 上只需对 Agent 说：
> “请按 `BOOTSTRAP.md` 重建我的 Mac 开发环境。”

## 安全原则

1. **纯只读扫描**：`scan` 不会修改本机任何文件或系统配置。
2. **零密钥读取**：敏感文件盘点仅检查路径与文件名，绝不读取文件内容。
3. **自动脱敏**：自动剔除 Git HTTP(S) URL 中内嵌的 Token/密码，自动脱敏 `LaunchAgents` 环境变量和命令行参数里的敏感字段。
4. **可移植路径**：所有 `$HOME` 路径自动规范化为 `~` / `$HOME`，即使新 Mac 换了用户名也能直接恢复。
5. **私有存放**：产出的蓝图包含你的软件列表与私有仓库地址，请保存在**私有 Git 仓库**或加密盘，切勿推送到公开仓库。

## 运行测试

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

## 开源协议

MIT — 见 [LICENSE](LICENSE).

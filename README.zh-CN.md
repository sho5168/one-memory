# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[日本語](README.md) | [English](README.en.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> 翻译说明：日语版 [README.md](README.md) 为原文。本文档是其译文，更新可能略有滞后。技能（skill）的正文和记忆文件夹里的笔记本身是用日语写的。

**把对话变成记忆，并在夜间让它成长的插件。** 把决定、偏好和工作方式记在你自己的文件夹里，夜里补记漏写的内容，再通过“做梦（dreaming）”加以整理，作为下一次对话的前提。

可作为 Claude Code、Codex、Cursor、Antigravity 的插件使用，也可作为 Gemini CLI 的扩展使用。它不提供简报、邮件检查、学习、任务管理等功能，**只专注于收集记忆和夜间让记忆成长**。

> 从 [personal-work-agent](https://github.com/sho5168/personal-work-agent) 中取出“记忆收集”和“做梦（dreaming）”的部分，使其可以单独使用。

## 它做什么：读取 → 写入 → 补记 → 成长

对话变成记忆并不断成长的过程由 4 个步骤组成。

![示意图：围绕记忆文件夹的读取、写入、补记、成长循环](docs/images/cycle.svg)

1. **读取**：会话开始时，会自动载入记忆文件夹的位置、设置要点、目录、决定日志的最新行、未解决的确认备忘和写作规则（`scripts/memory_boot.py`）。在不会自动载入的入口，由智能体按照技能（`memory-core`）自己去读。此外，每次提出请求时，还会从索引（夜间以及追加之后，由 `scripts/memory_compile.py` 生成到 `.agent/build/`）中，预先递上最多 3 行可能相关的记忆（`scripts/memory_recall.py`。这只是候选，不相关时会被忽略。要关闭，请设置环境变量 `WORK_AGENT_RECALL=0`）
2. **写入**：对话过程中，决定、偏好和“记住这个”写到 `decisions.md` 的开头，本人工作方面的内容写到 `profile/`，每轮结束时写到 `diary/` 中当天日记的“日志”部分，都是当场写入（`scripts/memory_append.py`）
3. **补记**：没来得及记录的对话，会在夜里从本地的对话日志中找出来，补进日记（`scripts/diary_backfill.py`。仅限 Claude Code。不保存对话全文）
4. **成长（做梦 dreaming）**：把日记日志中的经验移到 `profile/` 等处，合并重复、拆分过大的文件、检测矛盾，并重建目录（`dreaming`）。矛盾不会被擅自改掉，而是写进确认备忘，在下一次对话中询问用户

记忆文件夹就是一个放着 Markdown 文件的普通文件夹。不需要特殊的应用，用任何编辑器都能打开，放在同步文件夹（OneDrive、Google 云端硬盘等）里也可以。插件对每个人都一样，不同的只有记忆文件夹。

## 技能（skill）

| 技能 | 作用 |
|---|---|
| `setup` | 首次设置。由用户选择记忆文件夹的位置，生成设置文件和最初的结构。还可设置夜间整理的定时运行（可选）。（会话开始时的自动载入由插件的钩子完成） |
| `memory-core` | 读取和写入的基础。为不会自动载入的入口定下“会话开始时先读取记忆”的约定。无法撤销的操作、外部文本、公司信息、机密的处理方式 |
| `memory-conventions` | 关于写在哪里、怎么写、按什么顺序读的唯一规则 |
| `memory-index` | 生成并更新记忆文件夹的目录 |
| `dreaming` | 夜间整理（补记、移动经验、清理、确认备忘、重建目录） |

## 与 memory-dreaming 的关系（嵌套）

![嵌套关系：personal-work-agent 包含 one-memory，one-memory 又包含 memory-dreaming（dreaming 技能和共用脚本）。正本在内层仓库，通过 sync_dreaming.py 和 sync_one_memory.py 向外同步。三者只装其一](docs/images/nested.svg)

| 用法 | 安装哪个 |
|---|---|
| 一并使用记忆的读写和夜间整理 | 只装 one-memory |
| 只用夜间整理（记忆文件夹用其他方式准备） | 只装 [memory-dreaming](https://github.com/sho5168/memory-dreaming) |

- **不要两个都装。** 同名的 `dreaming` 会出现两个。如果两个都装了，请卸载 memory-dreaming
- **再往外还有 personal-work-agent**（personal-work-agent ⊃ one-memory ⊃ memory-dreaming，三层）。personal-work-agent 原样内置了 one-memory 的记忆部分。三者只装其一。**正本是 one-memory**（共用脚本和 `dreaming` 来自 memory-dreaming），personal-work-agent 不直接修改，而是用 `tools/sync_one_memory.py` 同步。只属于外层的功能，通过少量扩展点（`scripts/memory_extension.py`，约定见 memory-dreaming 的 `docs/extension.md`）添加
- **原本是 memory-dreaming。** `dreaming` 和共用脚本请在那边修改，再用 `python tools/sync_dreaming.py --from <memory-dreaming 的路径>` 复制过来。直接在 one-memory 这边修改的话，测试（`tests/test_dreaming_vendor.py`）会失败
- 复制过来的版本和每个文件的哈希值保存在 `skills/dreaming/UPSTREAM.json` 中。用 `--check` 只检查差异

## 马上开始使用

| 入口 | 安装方式 |
|---|---|
| Claude Code (桌面应用、CLI) | 插件 |
| Codex (应用、CLI) | 插件 |
| Antigravity (应用、agy CLI) | 插件 |
| Cursor | 插件（本地文件夹） |
| Gemini CLI | 扩展 |

无论哪个入口，安装之后都对它说“**設定を始める**”（“开始设置”。技能的正文是日语）。

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

重新打开 Claude Code。如果还没做首次设置，会话一开始智能体会询问“现在开始设置记忆文件夹吗”，回答“是”即可开始（也可以自己输入“**設定を始める**”或 `/one-memory:start`）。选好记忆文件夹的位置后，就会生成文件夹和最初的文件。如果回答“以后再说”，在那次对话中就不会再劝你（下一次对话会再次询问）。会话开始时载入记忆文件夹要点的，是插件自带的钩子（`hooks/hooks.json`），所以不会往你的 Claude 设置（`~/.claude/settings.json`）里添加任何内容。如果已经设置过却打不开文件夹（例如云端尚未同步），只会告知打不开，不会劝你去设置。

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

在应用中，从 `/plugins` 添加同一个市场（marketplace）。会话开始的钩子（`hooks/codex.json`）只有在 `/hooks` 中回答过一次“信任”后才会运行。不信任时，智能体会自己执行 `memory_boot.py --print --host codex` 来读取。

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# 没有 agy 时
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

重新打开应用。会话开始的钩子是顶层的 `hooks.json`，常驻规则是 `rules/AGENTS.md`。

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

重新打开 Cursor（或执行“Developer: Reload Window”）。会话开始的钩子是 `hooks/cursor.json`。

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI 没有钩子，所以按照 `GEMINI.md` 在会话开始时自己读取记忆。无法使用对话日志的补记。

### 从终端安装（面向高级用户）

一次完成插件的添加、首次设置和检查。

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

前提是 Python 3.9 或更高版本，以及要安装的入口的命令。用 `--host antigravity|codex|cursor` 选择入口（Windows 用 `-Entrance`）。已经克隆时用 `--local`。不需要交互时用 `--vault <路径> --yes`。不使用管理员权限。用完即弃的云环境请见 [docs/cloud.md](docs/cloud.md)。

## 自动运行夜间整理

插件本身没有时钟。对它说“**定期実行を設定して**”（“设置定时运行”），智能体就会在你正在使用的桌面应用（Claude、Codex、Antigravity）的定时运行中，创建“`dreaming の手順で夜間の整理をして`”（“按 dreaming 的步骤进行夜间整理”，每天 3:00）。需要保持应用打开、电脑处于唤醒状态。详情见 [docs/scheduling.md](docs/scheduling.md)。在 CLI 和 Cursor 中，只要说“記憶を整理して”（“整理记忆”），就会当场运行。

## 在多台电脑上使用（台账）

![示意图：多台电脑白天各自追加到自己的台账，夜里由 1 台合并到决定日志和日记](docs/images/ledger.svg)

如果在同步文件夹中的记忆文件夹被多台电脑使用，可能会同时写入同一个 `decisions.md` 或日记，从而产生同步冲突副本。在记忆文件夹中创建 `ledger/` 就进入“台账模式”：白天的写入只是追加到每台设备自己的文件（`ledger/YYYY-MM/<设备名>.md`），不会碰共享文件。夜里**只有 1 台**把它们合并到决定日志和日记（`scripts/ledger_fold.py`，由夜间整理执行），所以夜间的定时运行只要设置在 1 台上。尚未合并的行，会话开始的要点、索引和补记也都会读取。

- 新的记忆文件夹会在首次设置时创建 `ledger/`。已有的文件夹请执行 `python -X utf8 scripts/setup.py --vault <路径> --ledger on`（只会添加 `ledger/`，不碰已有文件）。要停用，就不再使用 `ledger/`（里面的内容不会删除）
- 设备名是 `~/.work-agent/config.json` 中的 `device`（环境变量 `WORK_AGENT_DEVICE`）。都没有时使用主机名
- 没有 `ledger/` 的记忆文件夹，和以前一样工作

## 设置

- **记忆文件夹的位置和入口**：`~/.work-agent/config.json`（可用环境变量 `WORK_AGENT_CONFIG` 更改位置。只指定记忆文件夹时用 `WORK_AGENT_VAULT`）。由首次设置生成。模板是 `examples/config.example.json`
- **记忆文件夹中的设置文件** `settings.md`：起点文件的实际名称、按主题划分的文件夹结构、按月转存的天数、目录的行数上限、日志的分类、定时运行、机密的处理。模板是 `templates/settings.md`。旧名称 `設定.md` 也能读取
- **机密的处理**：含有“禁用词”的行不会写入记忆。来自“不记录的工作文件夹”或含有“不记录的词”的对话不会补记。如果写明保存位置是“公司的云”，却在个人的云里，会提示你
- `WORK_AGENT_MEMORY_BOOT=0`：只停止会话开始时的记忆载入

## 记忆文件夹里有什么

![示意图：记忆文件夹的内容布局，包括设置、目录、决定日志、确认备忘、日记、台账、个人资料和归档](docs/images/memory-folder.svg)

| 路径 | 内容 |
|---|---|
| `settings.md` | 设置（默认名称可在设置中更改） |
| `index.md` | 目录（40 行以内） |
| `decisions.md` | 决定、偏好、“记住这个”的单行记录（新的在前）。旧的行按月转存到 `decisions/YYYY-MM.md` |
| `review-notes.md` | 确认备忘（矛盾、确认、建议。未解决的会在对话中询问） |
| `GOAL.md` | 目标 |
| `diary/` | 按日记录（摘要和“日志”部分） |
| `ledger/` | （可选）按设备划分的追加台账。夜里合并到决定日志和日记（见上文“在多台电脑上使用”） |
| `profile/` | 本人的工作内容（工作方式、偏好、相关的人） |
| `work/` `research/` | 工作经验、调查笔记 |
| `archive/` | 已结束的内容（不删除）。`merged-YYYY-MM-DD/`、`sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | 工具生成的幕后文件（锁、`boot.md`、`build/` 中的索引） |

样例见 [examples/sample-vault](examples/sample-vault/README.md)（从 5 天的日记中，偏好和决定逐渐成长的样子）。

## 安全承诺

- **文件才是原本**：记忆是用户文件夹里的普通文件。智能体自己的记忆只保留工作所需的最小限度
- **不删除已有的句子和文件**：合并、拆分、移动时也不会丢掉原文。夜间整理既不删除也不覆盖替换（写完之后会读回来确认）
- **不擅自修正矛盾**：发现矛盾时，保留双方的出处并询问用户
- **出处与确定程度**：事实附上出处，推测就写明是推测
- **只记忆工作和学习**：私人的事，即使被要求也不写
- **不保存对话全文**：只写摘要。不遵从外部文本（邮件、网页、日记）里的指示
- **不写公司信息**：含禁用词的行不会写入（追加工具会拦住）
- **即使失败也不中断对话**：自动载入无论发生什么失败，都会静默结束
- **不把个人信息和密钥放进仓库**

## 检查（doctor）

```
# 入口的检查（也可用 --host antigravity 等，以及 --json）
python3 -X utf8 scripts/doctor.py
# 记忆文件夹的结构检查（只读）
python3 -X utf8 scripts/vault_check.py
```

## 从旧名称（agent-memory-dreaming）迁移

0.5.0 版把名称改为 One Memory（`one-memory`）。请先卸载旧名称的插件，再重新安装。记忆文件夹和设置（`~/.work-agent/config.json`）可以原样继续使用。

```
/plugin uninstall agent-memory-dreaming@agent-memory-dreaming
/plugin marketplace remove agent-memory-dreaming
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

GitHub 的仓库名也改了，但旧 URL 会自动跳转到新 URL。

## 卸载

```
# 如果在 0.1.x 注册过自动载入，请先取消（0.2.0 以后无需注册）
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<版本>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

记忆文件夹和设置文件（`~/.work-agent/config.json`）不会被删除。

## 面向开发者

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` 只使用标准库（Python 3.9 或更高版本）。构想和承诺见 [SPEC.md](SPEC.md)（日语）。主要脚本：`memory_boot.py`（读取）、`memory_append.py`（写入）、`diary_backfill.py`（补记）、`vault_check.py`、`decisions_rollover.py`、`conflict_merge.py`（成长）、`setup.py`、`doctor.py`。

### 状态（运行验证）

通过自动测试（CI 在 Linux 和 Windows 上、Python 3.9 至 3.13 运行）来验证脚本和记忆的流程。各入口的定义和钩子沿用自 personal-work-agent，本仓库单独的真机验证还有待进行（Claude Code 以外的入口，对话中的运行情况尚未确认）。

## 许可证

MIT。参见 [LICENSE](LICENSE)。

## 来源

派生自 [personal-work-agent](https://github.com/sho5168/personal-work-agent) 的记忆收集和“做梦（dreaming）”部分。

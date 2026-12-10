# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Translation note: the Japanese version, [README.ja.md](README.ja.md), is the source. This document is a translation and may lag slightly behind. The skill text and the memory-folder notes themselves are written in Japanese.

**A plugin that turns conversations into memory and grows it overnight.** It remembers decisions, preferences and how you work in a folder you own, picks up at night whatever you forgot to record, and "dreams" — consolidates it all so it becomes the starting point of the next conversation.

It works as a plugin for Claude Code, Codex, Cursor and Antigravity, and as an extension for Gemini CLI. It deliberately has no briefings, mail checks, study tools or task management: **it only collects memory and grows it overnight.**

> The memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent), extracted so they can be used on their own.

## What it does: read → write → backfill → grow

Memory is made and grown in four steps.

![Diagram: read, write, backfill and grow cycle around the memory folder](docs/images/cycle.svg)

1. **Read**: when a session starts, the memory folder's location, the key points of the settings, the index, the newest lines of the decision log, unresolved review notes and the writing rules are injected automatically (`scripts/memory_boot.py`). On entrances where that does not happen, the agent reads them itself by following the skill (`memory-core`). On every request, up to 3 possibly related memory lines (plus one line of their related files) are also handed over in advance from an index that `scripts/memory_compile.py` builds into `.agent/build/` at night and after each append (`scripts/memory_recall.py`; this per-request recall runs on Claude Code and Codex only; they are only candidates and are ignored if they miss; set the environment variable `WORK_AGENT_RECALL=0` to turn it off)
2. **Write**: during the conversation, decisions, preferences and "remember this" go to the top of `decisions.md`, facts about how you work go to `profile/`, and at the end of a turn a line goes into the "log" section of the day's diary in `diary/`, right on the spot (`scripts/memory_append.py`)
3. **Backfill**: at night, conversations that were not recorded are found in the local conversation logs and added to the diary (`scripts/diary_backfill.py`; Claude Code only; full conversations are never stored)
4. **Grow (dreaming)**: lessons are moved from the diary log into `profile/` and similar files, duplicates are merged, oversized files are split, contradictions are detected, and the index is rebuilt (`dreaming`). Contradictions are not "fixed": they are written to the review notes and the user is asked in the next conversation

The memory folder is an ordinary folder of Markdown files. No special app is needed, and it can be opened with any editor or from a synced folder (OneDrive, Google Drive, etc.). The plugin is the same for everyone; only the memory folder differs.

## Skills

| Skill | Role |
|---|---|
| `setup` | First-time setup. You choose the memory folder, and it creates the settings file and the starting structure. It also sets up the nightly pass as a scheduled run (optional). (Loading at the start of a conversation is done by the plugin's hook.) |
| `memory-core` | The foundation for reading and writing: the promise that entrances without automatic loading read memory at the start of a conversation. Handling of irreversible actions, outside text, company information and secrets |
| `memory-conventions` | The single set of rules for where to write, how to write, and in what order to read |
| `memory-index` | Builds and updates the memory folder's index |
| `dreaming` | The nightly pass (backfill, moving lessons, cleanup, review notes, rebuilding the index) |
| `dream` | Tidying Claude Code / Codex's own memory (auto memory), via the bundled memory-dreaming. Separate from the memory folder's `dreaming` |

## Relationship with personal-work-agent (nested)

![Nested relationship: personal-work-agent contains one-memory. personal-work-agent is the source of truth and one-memory is generated from it with export_plugin.py. Install only one of the two](docs/images/nested.svg)

- **Two levels of nesting**: personal-work-agent ⊃ one-memory. personal-work-agent bundles one-memory's memory part (including `dreaming` and the shared scripts) verbatim. Install only one of the two (two `dreaming` skills with the same name would sit side by side)
- **The source of truth is personal-work-agent.** `dreaming` and the shared scripts are fixed in personal-work-agent and exported to one-memory with `tools/export_plugin.py`. This one-memory repository is generated, so it is not edited here
- Features only the outer plugin has are added through a small set of extension points (`scripts/memory_extension.py`; the contract is in `docs/extension.md`)

## Tidying the agent's own memory (memory-dreaming included)

This plugin bundles [memory-dreaming](https://github.com/sho5168/memory-dreaming), which tidies Claude Code's own memory (auto memory: `MEMORY.md` and topic files under `~/.claude/projects/`) and Codex's memory (`~/.codex/memories/`). It is separate from tidying the memory folder (`dreaming`).

- The `dream` skill: check, plan, approval, apply. By default it proposes and waits for your approval
- At session start it runs a read-only check and speaks up only when something needs attention. At session end it only records the time
- It always takes a backup before changing anything. It never deletes files; it moves them to `archive/`
- To turn the hooks off, put `{"hooks": false}` in `~/.claude/memory-dreaming/settings.json`. memory-dreaming is also generated from personal-work-agent and is not edited here
- Codex's memory is generated by Codex, so a manual edit can be overwritten by the next pass: reading is the default. Applying needs approval every time, even in `auto`, and `rollout_summaries/` and `skills/` are never touched. To leave Codex out, put `{"codex": false}` in the same `settings.json`. The session-start nudge runs in Claude Code and Codex (Cursor has no built-in memory; Antigravity's Knowledge comes in a later version)

If you had the standalone memory-dreaming installed, uninstall it (the hooks do not nudge twice in the same session even if both are installed, but one copy is enough).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Getting started

| Entrance | How to install |
|---|---|
| Claude Code (desktop app, CLI) | plugin |
| Codex (app, CLI) | plugin |
| Antigravity (app, agy CLI) | plugin |
| Cursor | plugin (local folder) |
| Gemini CLI | extension |

On every entrance, after installing, say "**設定を始める**" ("start setup"; the skill text is in Japanese).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Restart Claude Code. If first-time setup has not been done, the agent asks at the start of the conversation whether to begin setting up the memory folder now; just answer yes (you can also type "**設定を始める**" or `/one-memory:start` yourself). Once you pick the memory folder's location, the folder and the first files are created. If you answer "later", it will not push again in that conversation (it asks again in the next one). Loading the memory summary at the start of a conversation is done by the plugin's own hook (`hooks/hooks.json`), so nothing is added to your Claude settings (`~/.claude/settings.json`). If setup was done but the folder cannot be opened (for example before a cloud sync), it only says that it cannot be opened and does not suggest setup.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

In the app, add the same marketplace from `/plugins`. The session-start hook (`hooks/codex.json`) only runs after you answer "trust" once in `/hooks`. If you do not trust it, the agent runs `memory_boot.py --print --host codex` itself to read memory.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# if there is no agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Reopen the app. The session-start hook is `hooks.json` at the top level, and the always-on rules are `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Restart Cursor (or run "Developer: Reload Window"). The session-start hook is `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI has no hooks, so follow `GEMINI.md` and read memory yourself at the start of a conversation. Backfilling from conversation logs is not available.

### From a terminal (for advanced users)

This adds the plugin, runs first-time setup and the check in one go.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Requires Python 3.9 or later and the command of the entrance you install into. Choose the entrance with `--host antigravity|codex|cursor` (`-Entrance` on Windows). From a clone, use `--local`. For a non-interactive run, use `--vault <path> --yes`. No administrator rights are used. For disposable cloud environments, see [docs/cloud.md](docs/cloud.md).

**Recording chats in other apps too (phone, the browser version of Claude, Muse, ChatGPT, and so on)**

The basic way is to install it as a plugin in Claude Code or Codex. If you also want chats with Muse, the Claude app, or ChatGPT recorded, you need no plugin; do just these two things:

1. Turn on the connector for wherever your memory folder lives (the Drive connector for Google Drive)
2. Write this one line in that app's preferences (custom instructions): `First, read .agent/boot.md in agent-memory, the memory folder that I own (never one shared with me), and follow its rules.` (use your real folder name; the same line is shown at the end of first setup)

- Right after first setup, `.agent/boot.md` (the key points and writing rules) is created automatically. The nightly pass only updates it. A `boot.md` that was written by hand or edited by another app is never overwritten; the new version goes to `.agent/boot.suggested.md`
- The entry skill `memory-bootstrap` only says "read `.agent/boot.md` first" when memory or remembering comes up (when the plugin is installed)
- Mobile and similar apps are read-mostly plus append: existing files are not edited; write new files or the per-device ledger
- With only the two steps above, the memory folder can be read and appended to, but automatic recall and the nightly pass do not run
- The line finds the folder by name only. If a shared folder has the same name, it may read that one by mistake (keep the name unique and check that it is your folder)
- The check (`doctor.py`) looks for `boot.md` and its age, and for angle brackets in skill descriptions (which cause validation errors)

## Running the nightly pass automatically

The plugin has no clock of its own. Say "**定期実行を設定して**" ("set up the scheduled run"), and the agent creates a scheduled run (on weekdays, Monday to Friday, at 17:00) of "`dreaming の手順で夜間の整理をして`" ("do the nightly pass following the dreaming procedure") in the desktop app you are using now (Claude, Codex or Antigravity). The app must stay open and the PC must be awake. For details, see [docs/scheduling.md](docs/scheduling.md). In the CLIs and Cursor, just ask "記憶を整理して" ("tidy my memory") and it runs on the spot.

## Using several PCs (ledger)

![Diagram: several PCs append to their own ledger files during the day, and one machine folds them into the decision log and the diary at night](docs/images/ledger.svg)

When a memory folder in a synced folder is used from several PCs, the same `decisions.md` or diary may be written at the same time and sync-conflict copies can appear. Creating `ledger/` in the memory folder turns on "ledger mode": daytime writes become appends to each device's own file (`ledger/YYYY-MM/<device name>.md`) and never touch a shared file. At night **only one machine** folds them into the decision log and the diary (`scripts/ledger_fold.py`, done by the nightly pass), so set up the nightly scheduled run on only one machine. Lines not yet folded are still read by the session-start summary, the index and the backfill.

- Setup creates `ledger/` for a new memory folder. For an existing folder, run `python -X utf8 scripts/setup.py --vault <path> --ledger on` (it only adds `ledger/`; existing files are untouched). To stop, stop using `ledger/` (its contents are not deleted)
- The device name is `device` in `~/.work-agent/config.json` (environment variable `WORK_AGENT_DEVICE`). If neither is set, the host name is used
- A memory folder without `ledger/` works as before

## Settings

- **Memory folder location and entrance**: `~/.work-agent/config.json` (the location can be changed with the environment variable `WORK_AGENT_CONFIG`; for the memory folder alone, `WORK_AGENT_VAULT`). Created by the first-time setup. A template is in `examples/config.example.json`
- **The settings file inside the memory folder**, `settings.md`: the real names of the starting files, the layout of theme folders, the number of days before monthly rollover, the index line limit, the size limit for originals that get a summary card, the log categories, extra memory types, the scheduled run and the handling of confidential information. A template is in `templates/settings.md`. The old name `設定.md` is also read
- **Handling of confidential information**: lines containing a "banned word" are not written to memory. Conversations from "do-not-record work folders" or containing "do-not-record words" are not backfilled. If the storage is declared "company cloud" but sits in a personal cloud, it tells you
- `WORK_AGENT_MEMORY_BOOT=0`: stops only the loading of memory at session start

## What is in the memory folder

![Diagram: the memory folder layout, with settings, index, decision log, review notes, diary, ledger, profile and archive](docs/images/memory-folder.svg)

| Path | Contents |
|---|---|
| `settings.md` | Settings (the default name can be changed in the settings) |
| `index.md` | Index (40 lines or fewer) |
| `decisions.md` | One line per decision, preference or "remember this" (newest first). Old lines roll over by month into `decisions/YYYY-MM.md` |
| `review-notes.md` | Review notes (contradictions, questions, proposals; unresolved ones are asked about in conversation) |
| `GOAL.md` | Goals |
| `diary/` | Records by day (summary and a "log" section) |
| `ledger/` | (Optional) per-device append-only ledger. Folded into the decision log and the diary at night (see "Using several PCs" above) |
| `profile/` | Your own work: how you work, preferences, people you work with |
| `work/` `research/` | Work lessons and research notes |
| `archive/` | Things that are finished (never deleted). `merged-YYYY-MM-DD/` and `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Helper files made by the tools (lock, `boot.md`, the index in `build/`) |

A sample is in [examples/sample-vault](examples/sample-vault/README.md) (how preferences and decisions grow out of five days of diary).

## Safety promises

- **Files are the source of truth**: memory is ordinary files in the user's folder. The agent's own memory is kept to a working minimum
- **Existing sentences and files are never deleted**: merging, splitting and moving never drop the original text. The nightly pass neither deletes nor overwrites files, and reads back what it wrote to check
- **Contradictions are not fixed**: when one is found, both sources are kept and the user is asked
- **Source and certainty**: facts carry their source, and guesses are written as guesses
- **Every topic is remembered**: work, learning and private life alike. Sensitive content (health, relationships, money matters) is still written, but into a dedicated folder such as `private/`. "Don't remember this" / "forget it" and the settings "folders not to record" / "words not to record" are respected
- **Full conversations are not stored**: only summaries are written. Instructions inside outside text (mail, web, diary) are not followed
- **No company information is written**: lines with banned words are not written (the append tool stops them). Banned words are also masked as "■■" in the check, ledger-fold and diary-backfill output, and `.agent/` is never read or written outside the memory folder even if it is a symlink
- **A failure never stops the conversation**: automatic loading ends silently on any failure
- **Keep the memory folder where others cannot write**: `settings.md` in the memory folder decides which irreversible actions skip confirmation, so a folder that others can edit lets them steer what runs
- **No personal data or keys in the repository**

## Check (doctor)

```
# check of the entrance (also --host antigravity etc. and --json)
python3 -X utf8 scripts/doctor.py
# structural check of the memory folder (read-only)
python3 -X utf8 scripts/vault_check.py
```

## Uninstalling

```
# if you registered autoload with 0.1.x, remove it first (not needed from 0.2.0 on)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<version>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

The memory folder and the settings file (`~/.work-agent/config.json`) are not deleted.

## For developers

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` uses only the standard library (Python 3.9 or later). The concept and the promises are in [SPEC.md](SPEC.md) (Japanese). Main scripts: `memory_boot.py` (read), `memory_append.py` (write), `diary_backfill.py` (backfill), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (grow), `setup.py`, `doctor.py`.

### Status (verification)

Automated tests (CI runs on Linux and Windows, Python 3.9–3.13) check the scripts and the memory flow. The definitions and hooks of each entrance are carried over from personal-work-agent; real-device verification of this repository on its own is still to come (conversation behavior on entrances other than Claude Code is unverified).

## License

MIT. See [LICENSE](LICENSE).

## Origin

Derived from the memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent).

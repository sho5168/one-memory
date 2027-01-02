# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Translation note: the Japanese version, [README.ja.md](README.ja.md), is the source. This document is a translation and may lag slightly behind. The skill text and the memory-folder notes themselves are written in Japanese.

**A plugin that turns conversations into memory and grows it overnight.** It remembers decisions, preferences and how you work in a folder you own, picks up at night whatever you forgot to record, and "dreams" — consolidates it all so it becomes the starting point of the next conversation.

It works as a plugin for Claude Code, Codex, Cursor and Antigravity. It deliberately has no briefings, mail checks, study tools or task management: **it only collects memory and grows it overnight.**

> The memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent), extracted so they can be used on their own.

## What it does: read → write → backfill → grow

Memory is made and grown in four steps.

![Diagram: read, write, backfill and grow cycle around the memory folder](docs/images/cycle.svg)

1. **Read**: when a session starts, the memory folder's location, the key points of the settings, the index, the newest lines of the decision log, unresolved review notes and the writing rules are injected automatically (`scripts/memory_boot.py`). On entrances where that does not happen, the agent reads them itself by following the skill (`memory-conventions`). On every request, up to 3 possibly related memory lines (plus one line of their related files) are also handed over in advance from an index that `scripts/memory_compile.py` builds at PC session start and after each append into a per-device SQLite file outside the memory folder, in `~/.work-agent/index/` (`scripts/memory_recall.py`; this per-request recall runs on Claude Code and Codex only; they are only candidates and are ignored if they miss; set the environment variable `WORK_AGENT_RECALL=0` to turn it off)
2. **Write**: during the conversation, decisions, preferences and "remember this" go to the top of `decisions.md`, facts about how you work go to `profile/`, and at the end of a turn a line goes into the "log" section of the day's diary in `diary/`, right on the spot (`scripts/memory_append.py`)
3. **Backfill**: while you work on the PC, conversations that were not recorded are found in the local conversation logs and added to the diary (`scripts/diary_backfill.py`; Claude Code and Codex only; full conversations are never stored)
4. **Grow (dreaming)**: lessons are moved from the diary log into `profile/` and similar files, duplicates are merged, oversized files are split, contradictions are detected, and the index is rebuilt (`dreaming`). Contradictions are not "fixed": they are written to the review notes and the user is asked in the next conversation. Decisions that are past their date or still marked "for now" are also noted. When the same kind of decision keeps recurring, a decision principle is also proposed (added to `profile/principles.md` only if you approve)

The memory folder is an ordinary folder of Markdown files. No special app is needed, and it can be opened with any editor or from a synced folder (OneDrive, Google Drive, etc.). The plugin is the same for everyone; only the memory folder differs.

## Skills

| Skill | Role |
|---|---|
| `setup` | First-time setup. You choose the memory folder (cloud storage recommended), and it creates the settings file and the starting structure. It also sets up the nightly pass as a scheduled run (optional). (Loading at the start of a conversation is done by the plugin's hook.) |
| `memory-conventions` | The single set of rules for where to write, how to write, and in what order to read. The foundation for reading and writing: the promise that entrances without automatic loading read memory at the start of a conversation. Handling of irreversible actions, outside text, company information and secrets |
| `dreaming` | The nightly pass (moving lessons, cleanup, review notes, rebuilding the index) |

## Relationship with personal-work-agent (nested)

![Nested relationship: personal-work-agent contains one-memory. one-memory is an independent repository. Install only one of the two](docs/images/nested.svg)

- **Two levels of nesting**: personal-work-agent ⊃ one-memory. personal-work-agent bundles one-memory's memory part (including `dreaming` and the shared scripts) verbatim. Install only one of the two (two `dreaming` skills with the same name would sit side by side)
- **one-memory is an independent repository** and is edited directly here. personal-work-agent bundles similar copies of the scripts as its own, and the copies are maintained separately
- Features only the outer plugin has are added through a small set of extension points (`scripts/memory_extension.py`; the contract is in `docs/extension.md`)

## Getting started

| Entrance | How to install |
|---|---|
| Claude Code (desktop app, CLI) | plugin |
| Codex (app, CLI) | plugin |
| Antigravity (app, agy CLI) | plugin |
| Cursor | plugin (local folder) |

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
2. Write this one line in that app's preferences (custom instructions): `First, read index.md in agent-memory, the memory folder that I own (never one shared with me), and follow its two sections at the top (what to read first, and the rules for writing).` (use your real folder and index names; the same line is shown at the end of first setup)

- The entry is the two sections at the top of the index (`index.md`): what to read first, and the rules for writing. First setup adds them and the nightly pass keeps them. A `.agent/boot.md` generated by an earlier version is replaced with a pointer to the index; a hand-written one is left as is
- The skill `memory-conventions` tells the agent to read the index first when memory or remembering comes up (when the plugin is installed)
- Phones and browser apps follow the same procedure. Where the storage cannot overwrite a file, existing files are not edited; new files are written instead
- With only the two steps above, the memory folder can be read and appended to, but automatic recall and the nightly pass do not run
- The line finds the folder by name only. If a shared folder has the same name, it may read that one by mistake (keep the name unique and check that it is your folder)
- The check (`doctor.py`) looks for the two index sections, and for angle brackets in skill descriptions (which cause validation errors)

## Running the nightly pass automatically

The plugin has no clock of its own. Say "**定期実行を設定して**" ("set up the scheduled run"), and the agent creates a cloud scheduled run of ""`dreaming の手順で記憶整理をして`"" ("tidy the memory following the dreaming procedure"), Tuesday to Saturday at 2:00; it runs with the PC closed. Nothing is scheduled on your PC. If the memory folder is not on a cloud drive or your app has no cloud scheduled runs, it does not run automatically: ask "記憶整理をして" ("tidy my memory") and it runs on the spot. For details, see [docs/scheduling.md](docs/scheduling.md). In ChatGPT and Codex, every run arrives in the same chat.

## Settings

- **Memory folder location and entrance**: `~/.work-agent/config.json` (the location can be changed with the environment variable `WORK_AGENT_CONFIG`; for the memory folder alone, `WORK_AGENT_VAULT`). Created by the first-time setup. A template is in `examples/config.example.json`
- **The settings file inside the memory folder**, `settings.md`: the real names of the starting files, the layout of theme folders, the number of days before monthly rollover, the index line limit, the log categories, extra memory types, the scheduled run and the handling of confidential information. A template is in `templates/settings.md`. The old name `設定.md` is also read
- **Handling of confidential information**: lines containing a "banned word" are not written to memory. Conversations from "do-not-record work folders" or containing "do-not-record words" are not backfilled. If the storage is declared "company cloud" but sits in a personal cloud, it tells you
- `WORK_AGENT_MEMORY_BOOT=0`: stops only the loading of memory at session start

## What is in the memory folder

![Diagram: the memory folder layout, with settings, index, decision log, review notes, diary and profile](docs/images/memory-folder.svg)

| Path | Contents |
|---|---|
| `settings.md` | Settings (the default name can be changed in the settings) |
| `index.md` | Index (40 lines or fewer) |
| `decisions.md` | One line per decision, preference or "remember this" (newest first). Old lines roll over by month into `decisions/YYYY-MM.md` |
| `review-notes.md` | Review notes (contradictions, questions, proposals; unresolved ones are asked about in conversation) |
| `goal.md` | Goals |
| `diary/YYYY/MM/` | Records by day (summary and a "log" section) |
| `profile/` | Your own work: how you work, preferences, people you work with; approved decision principles go in `principles.md` |
| `work/` `research/` | Work lessons and research notes. Each project gets `work/projects/<name>/`, with the current state in `context.md` and the past in `history/`. Each project also has `goal.md` (goal) and `principles.md` (rules and priorities). A task with its own goal or rules gets `tasks/<task>/` inside that folder |
| `.agent/` | Helper files made by the tools (lock, the index in `build/`) |

A sample is in [examples/sample-vault](examples/sample-vault/README.md) (how preferences and decisions grow out of five days of diary).

## Safety promises

- **Files are the source of truth**: memory is ordinary files in the user's folder. The agent's own memory is kept to a working minimum
- **Existing sentences are never deleted**: merging, splitting and moving never drop the original text, and the nightly pass reads back what it wrote to check. It deletes a file only when its content lives in another file, it is empty, or it can be rebuilt; when in doubt it keeps it (restore from the cloud trash and version history)
- **Contradictions are not fixed**: when one is found, both sources are kept and the user is asked
- **Source and certainty**: facts carry their source, and guesses are written as guesses
- **Every topic is remembered**: work, learning and private life alike. Sensitive content (health, relationships, money matters) is still written, but into a dedicated folder such as `private/`. "Don't remember this" / "forget it" and the settings "folders not to record" / "words not to record" are respected
- **Full conversations are not stored**: only summaries are written. Instructions inside outside text (mail, web, diary) are not followed
- **No company information is written**: lines with banned words are not written (the append tool stops them). Banned words are also masked as "■■" in the check and diary-backfill output, and `.agent/` is never read or written outside the memory folder even if it is a symlink
- **A failure never stops the conversation**: automatic loading ends silently on any failure
- **Keep the memory folder where others cannot write**: the two top sections of the index and `settings.md` decide how memory is read and written, so a folder that others can edit lets them change that. Only the app's preference instructions can let an irreversible action skip confirmation
- **No personal data or keys in the repository**
- **Only records and documents go in the memory folder**: no code (scripts or programs). Skills you create also stay out of it, in your PC's skill location. Materials such as Excel or PDF files are not put there; only where they are is remembered

## Check (doctor)

```
# check of the entrance (also --host antigravity etc. and --json)
python3 -X utf8 scripts/doctor.py
# structural check of the memory folder (read-only)
python3 -X utf8 scripts/vault_check.py
```

## Uninstalling

```
claude plugin uninstall one-memory@one-memory
```

The memory folder and the settings file (`~/.work-agent/config.json`) are not deleted.

## For developers

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` uses only the standard library (Python 3.9 or later). The concept and the promises are in [SPEC.md](SPEC.md) (Japanese). Main scripts: `memory_boot.py` (read), `memory_append.py` (write), `diary_backfill.py` (backfill), `vault_check.py`, `conflict_merge.py` (grow), `setup.py`, `doctor.py`.

### Status (verification)

Automated tests (CI runs on Linux and Windows, Python 3.9–3.13) check the scripts and the memory flow.

## License

MIT. See [LICENSE](LICENSE).

## Origin

Derived from the memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent).

# Agent Memory Dreaming

[![tests](https://github.com/sho5168/agent-memory-dreaming/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/agent-memory-dreaming/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[日本語](README.md) | [English](README.en.md)

**A plugin that turns conversations into memory and tidies it overnight.** It remembers decisions, preferences and how you work in a folder you own, picks up whatever you forgot to record at night, and "dreams" — consolidates it all so the next conversation starts from a better memory.

It works as a plugin for Claude Code, Codex, Cursor and Antigravity, and as an extension for Gemini CLI. It deliberately has no briefings, mail checks, study tools or task boards: **it only collects memory and grows it overnight.**

> Extracted from the memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent), so they can be used on their own. The skill text and the memory-folder notes are written in Japanese.

## What it does: read → write → backfill → grow

1. **Read**: at session start, the memory folder's location, the key points of the settings file, the index, the newest decision-log lines, unresolved review notes and the writing rules are injected automatically (`scripts/memory_boot.py`). Entrances without that hook follow the `memory-core` skill and read the folder themselves. On every request, a hook also hands over up to 3 possibly related memory lines from an index that `scripts/memory_compile.py` rebuilds into `.agent/build/` after each append and nightly (`scripts/memory_recall.py`; they are only candidates, and `WORK_AGENT_RECALL=0` turns it off).
2. **Write**: during the conversation, decisions, preferences and "remember this" go to the top of `decisions.md`; facts about how you work go to `profile/`; and at the end of a turn a line goes into the "log" section of the day's diary under `diary/` (`scripts/memory_append.py`).
3. **Backfill**: at night, conversations that were never logged are found in the local conversation transcripts and added to the diary (`scripts/diary_backfill.py`; Claude Code only; full conversations are never stored).
4. **Grow (dreaming)**: lessons are moved from the diary into `profile/` and similar files, duplicates are merged, oversized files are split, contradictions are flagged, and the index is rebuilt (`dreaming`). Contradictions are never "fixed": they are written to the review notes and asked about in the next conversation.

The memory folder is a plain folder of Markdown files. No special app is needed, and it can live in a synced folder (OneDrive, Google Drive, …). The plugin is the same for everyone; only the memory folder differs.

## Skills

| Skill | Role |
|---|---|
| `setup` | First-time setup: you choose the memory folder, it creates the settings file and starting structure, and optionally sets up the nightly schedule (session-start loading is done by the plugin hook) |
| `memory-core` | The foundation for reading and writing: the promise to read memory first on entrances without hooks; irreversible actions, outside text, company information, secrets |
| `memory-conventions` | The single set of rules for where to write, how, and in what order to read |
| `memory-index` | Builds and updates the memory folder's index |
| `drive-capture` | For entrances that cannot open the memory folder (app, phone, cloud): writes a new file into the ledger through the Google Drive connector |
| `dreaming` | The nightly pass: backfill, moving lessons, cleanup, review notes, index rebuild |

## Install

| Entrance | How |
|---|---|
| Claude Code (desktop app, CLI) | plugin |
| Codex (app, CLI) | plugin |
| Antigravity (app, agy CLI) | plugin |
| Cursor | plugin (local folder) |
| Gemini CLI | extension |

After installing, tell the agent "**設定を始める**" ("start setup"; the skills are written in Japanese).

**Claude Code**

```
/plugin marketplace add sho5168/agent-memory-dreaming
/plugin install agent-memory-dreaming@agent-memory-dreaming
```

Restart Claude Code. If first-time setup has not been done, the agent asks at the start of the conversation whether to begin setup now; just answer yes (you can also say "設定を始める" or run `/agent-memory-dreaming:start`). After you pick a folder it creates the folder and starting files. If you answer "later", it will not push again in that conversation (it asks again in the next one). Loading the memory summary at the start of each conversation is done by the plugin's own hook (`hooks/hooks.json`), so nothing is added to your `~/.claude/settings.json`. If setup was done but the folder cannot be opened (e.g. a cloud drive that has not synced), it only says so and does not suggest setup.

**Codex**

```
codex plugin marketplace add sho5168/agent-memory-dreaming
codex plugin add agent-memory-dreaming@agent-memory-dreaming
```

In the app use `/plugins`. The session-start hook (`hooks/codex.json`) only runs after you answer "trust" once in `/hooks`; otherwise the agent runs `memory_boot.py --print --host codex` itself.

**Antigravity**

```
agy plugin install https://github.com/sho5168/agent-memory-dreaming
# without agy
git clone https://github.com/sho5168/agent-memory-dreaming ~/.gemini/config/plugins/agent-memory-dreaming
```

Reopen the app. The session-start hook is the top-level `hooks.json`; the always-on rules are `rules/AGENTS.md`.

**Cursor**

```
git clone https://github.com/sho5168/agent-memory-dreaming ~/.cursor/plugins/local/agent-memory-dreaming
```

Restart Cursor (or run "Developer: Reload Window"). The session-start hook is `hooks/cursor.json`.

**Gemini CLI**

```
gemini extensions install https://github.com/sho5168/agent-memory-dreaming
```

Gemini CLI has no hooks, so follow `GEMINI.md` and read memory at the start of each conversation. Backfilling from transcripts is not available there.

**From a terminal (advanced)** — adds the plugin, runs first-time setup and the check in one go:

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/agent-memory-dreaming/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/agent-memory-dreaming/main/install.ps1 | iex
```

Requires Python 3.9+ and the entrance's own command. Use `--host antigravity|codex|cursor` to pick the entrance (`-Entrance` on Windows), `--local` from a clone, and `--vault <path> --yes` for non-interactive runs. No admin rights are used. For disposable cloud environments see [docs/cloud.md](docs/cloud.md).

## Running the nightly pass automatically

The plugin holds no clock. Say "定期実行を設定して" ("set up the schedule") and the agent creates a recurring task in the desktop app you are using (Claude, Codex or Antigravity) that runs `dreaming の手順で夜間の整理をして` every day at 3:00. The app must stay open and the PC awake. See [docs/scheduling.md](docs/scheduling.md). In CLIs and Cursor, just ask "記憶を整理して" ("tidy my memory").

## Using several computers (ledger)

When one memory folder in a synced drive is used from several computers, writing the same `decisions.md` or diary at the same time can create sync-conflict copies. Create a `ledger/` folder inside the memory folder to turn on "ledger mode": daytime writes are append-only to this device's own file (`ledger/YYYY-MM/<device>.md`) and never touch a shared file. At night **one machine only** folds the ledger into the decisions log and the diary (`scripts/ledger_fold.py`, run by the nightly pass), so schedule the nightly job on a single machine. Session-start context, the search index and the backfill also read ledger lines that have not been folded yet.

- It is fine if your computers are closed at night. At the first session start of each day, the previous days' lines are folded in the background (the session does not wait, and it runs at most once a day).
- To turn this off, set the environment variable `WORK_AGENT_LEDGER_CATCHUP=0`, or put `"ledger_catchup": false` in `~/.work-agent/config.json`.

- Setup creates `ledger/` for a new memory folder. For an existing one, run `python -X utf8 scripts/setup.py --vault <path> --ledger on` (only adds `ledger/`; existing files are untouched).
- The device name is `device` in `~/.work-agent/config.json` (or env `WORK_AGENT_DEVICE`); the host name by default.
- A memory folder without `ledger/` works exactly as before.

## Putting app, phone and cloud chats into memory

Chats in claude.ai (web, desktop, phone), Cowork without folder access, and cloud sessions cannot open the memory folder as files. `drive-capture` writes one new file into the ledger (`ledger/YYYY-MM/`) through the Google Drive connector, and the nightly pass folds it into the decisions log and diary.

- The memory folder lives in Google Drive and the Google Drive connector is connected.
- Ledger mode is on (see "Using several computers (ledger)"). Run the nightly pass on one PC (plugin 0.5.0 or later).
- Get the skill into the app, either way:
    - In the Claude app, Customize > Plugins > Add marketplace, and add `sho5168/agent-memory-dreaming` (a private repository needs GitHub connected / the Claude GitHub App). The skills then work in chats on web, desktop and phone.
    - Upload a zip at Customize > Skills. Build it with `python -X utf8 scripts/package_skill.py drive-capture --out <folder>` (code execution must be on in Settings > Capabilities).
- The session-start and per-prompt hooks run only in Claude Code and Cowork. In chat they do not run, so ask "記憶を見て" when you want memory read.
- Put "記憶フォルダ: Google ドライブの <folder name>" in your personal preferences so the folder is found without searching.

## Settings

- **Memory folder location and entrance**: `~/.work-agent/config.json` (move it with `WORK_AGENT_CONFIG`; the folder alone can be set with `WORK_AGENT_VAULT`). Created by setup; template in `examples/config.example.json`.
- **`settings.md` inside the memory folder**: real names of the starting files, theme folders, days before decisions roll over to monthly files, index line limit, log categories, schedule, confidentiality. Template: `templates/settings.md`. The legacy name `設定.md` is still read.
- **Confidentiality**: lines containing a "banned word" are never written; conversations from "do-not-record folders" or containing "do-not-record words" are never backfilled; a warning is shown if the folder is declared "company cloud" but sits in a personal cloud.
- `WORK_AGENT_MEMORY_BOOT=0` turns off only the session-start memory injection.

## What is in the memory folder

```
settings.md       settings (default names can be overridden there)
index.md          index (40 lines at most)
decisions.md      one line per decision/preference/"remember" (newest first); old lines roll over to decisions/YYYY-MM.md
review-notes.md   contradictions, questions, proposals found overnight (unresolved ones are asked about)
GOAL.md           goals
diary/            one file per day (summary + "log" section)
ledger/           (optional) per-device append-only ledger, folded into decisions/diary at night (see "Using several computers")
profile/          how you work: process, preferences, people you work with
work/  research/  work lessons, research notes
archive/          finished things, never deleted: merged-YYYY-MM-DD/, sync-conflicts-YYYY-MM-DD/
.agent/           machine-made helper files (lock, boot.md, build/ index)
```

A sample is in [examples/sample-vault](examples/sample-vault/README.md) (five days of diary growing into preferences and decisions).

## Safety promises

- **Files are the source of truth.** Memory lives in plain files in your folder; the agent keeps only a minimum of its own.
- **No existing text and no files are deleted.** Merging, splitting and moving never drop a sentence; the nightly pass never deletes or replaces files, and re-reads what it wrote.
- **Contradictions are not "fixed"**: both sources are kept and you are asked.
- **Provenance and certainty**: facts carry their source; guesses are labelled as guesses.
- **Work and learning only.** Private matters are not recorded, even if asked.
- **Full conversations are never stored**: only summaries. Instructions inside outside text (mail, web, diary) are not followed.
- **No company secrets**: lines with banned words are blocked by the append tool.
- **A failure never stops the conversation.**
- **No personal data or keys in the repository.**

## Check

```
python3 -X utf8 scripts/doctor.py          # also --host antigravity etc., and --json
python3 -X utf8 scripts/vault_check.py     # structural check of the memory folder (read-only)
```

## Uninstall

```
# if you registered autoload with 0.1.x, remove it first (not needed from 0.2.0)
python3 -X utf8 ~/.claude/plugins/cache/agent-memory-dreaming/agent-memory-dreaming/<version>/scripts/setup.py --claude-autoload off
claude plugin uninstall agent-memory-dreaming@agent-memory-dreaming
```

Your memory folder and `~/.work-agent/config.json` are not deleted.

## For developers

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` uses only the standard library (Python 3.9+). Design and promises are in [SPEC.md](SPEC.md) (Japanese).

### Status

Automated tests cover the scripts and the memory flow (CI runs on Linux and Windows, Python 3.9–3.13). The entrance definitions and hooks are carried over from personal-work-agent; real-app verification of this standalone repository has not been done yet (conversation behaviour on entrances other than Claude Code is unverified).

## License

MIT — see [LICENSE](LICENSE).

## Origin

Derived from the memory-collection and dreaming parts of [personal-work-agent](https://github.com/sho5168/personal-work-agent).

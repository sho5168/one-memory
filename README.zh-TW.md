# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[日本語](README.md) | [English](README.en.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> 翻譯說明：日文版 [README.md](README.md) 為原文。本文件是其譯文，更新可能略有延遲。技能（skill）的內文與記憶資料夾裡的筆記本身是以日文撰寫。

**把對話變成記憶，並在夜間讓它成長的外掛。** 把決定、偏好與工作方式記在你自己的資料夾裡，夜裡補記漏寫的內容，再透過「做夢（dreaming）」加以整理，作為下一次對話的前提。

可作為 Claude Code、Codex、Cursor、Antigravity 的外掛使用，也可作為 Gemini CLI 的擴充功能使用。它不提供簡報、郵件檢查、學習、任務管理等功能，**只專注於收集記憶與夜間讓記憶成長**。

> 從 [personal-work-agent](https://github.com/sho5168/personal-work-agent) 中取出「記憶收集」與「做夢（dreaming）」的部分，讓它可以單獨使用。

## 它做什麼：讀取 → 寫入 → 補記 → 成長

對話變成記憶並不斷成長的流程由 4 個步驟組成。

![示意圖：圍繞記憶資料夾的讀取、寫入、補記、成長循環](docs/images/cycle.svg)

1. **讀取**：工作階段開始時，會自動載入記憶資料夾的位置、設定重點、目錄、決定日誌的最新行、未解決的確認備忘與寫作規則（`scripts/memory_boot.py`）。在不會自動載入的入口，由代理人依照技能（`memory-core`）自己去讀。此外，每次提出請求時，還會從索引（夜間以及追加之後，由 `scripts/memory_compile.py` 產生到 `.agent/build/`）中，預先遞上最多 3 行可能相關的記憶（`scripts/memory_recall.py`。這只是候選，不相關時會被忽略。要停用，請設定環境變數 `WORK_AGENT_RECALL=0`）
2. **寫入**：對話過程中，決定、偏好與「記住這個」寫到 `decisions.md` 的開頭，本人工作方面的內容寫到 `profile/`，每輪結束時寫到 `diary/` 中當天日記的「日誌」部分，都是當場寫入（`scripts/memory_append.py`）
3. **補記**：沒來得及記錄的對話，會在夜裡從本機的對話日誌中找出來，補進日記（`scripts/diary_backfill.py`。僅限 Claude Code。不儲存對話全文）
4. **成長（做夢 dreaming）**：把日記日誌中的經驗移到 `profile/` 等處，合併重複、拆分過大的檔案、偵測矛盾，並重建目錄（`dreaming`）。矛盾不會被擅自改掉，而是寫進確認備忘，在下一次對話中詢問使用者

記憶資料夾就是一個放著 Markdown 檔案的一般資料夾。不需要特殊的應用程式，用任何編輯器都能開啟，放在同步資料夾（OneDrive、Google 雲端硬碟等）裡也可以。外掛對每個人都一樣，不同的只有記憶資料夾。

## 技能（skill）

| 技能 | 作用 |
|---|---|
| `setup` | 首次設定。由使用者選擇記憶資料夾的位置，建立設定檔與最初的結構。也可設定夜間整理的定期執行（選用）。（工作階段開始時的自動載入由外掛的 hook 負責） |
| `memory-core` | 讀取與寫入的基礎。為不會自動載入的入口訂下「工作階段開始時先讀取記憶」的約定。無法復原的操作、外部文字、公司資訊、機密的處理方式 |
| `memory-conventions` | 關於寫在哪裡、怎麼寫、依什麼順序讀的唯一規則 |
| `memory-index` | 建立並更新記憶資料夾的目錄 |
| `dreaming` | 夜間整理（補記、移動經驗、清理、確認備忘、重建目錄） |

## 與 memory-dreaming 的關係（巢狀）

![巢狀關係：personal-work-agent 包含 one-memory，one-memory 又包含 memory-dreaming（dreaming 技能與共用腳本）。正本在內層儲存庫，透過 sync_dreaming.py 與 sync_one_memory.py 向外同步。三者只裝其一](docs/images/nested.svg)

| 用法 | 安裝哪個 |
|---|---|
| 一併使用記憶的讀寫與夜間整理 | 只安裝 one-memory |
| 只用夜間整理（記憶資料夾以其他方式準備） | 只安裝 [memory-dreaming](https://github.com/sho5168/memory-dreaming) |

- **不要兩個都安裝。** 同名的 `dreaming` 會出現兩個。如果兩個都裝了，請移除 memory-dreaming
- **再往外還有 personal-work-agent**（personal-work-agent ⊃ one-memory ⊃ memory-dreaming，三層）。personal-work-agent 原樣內建了 one-memory 的記憶部分。三者只裝其一。**正本是 one-memory**（共用腳本與 `dreaming` 來自 memory-dreaming），personal-work-agent 不直接修改，而是用 `tools/sync_one_memory.py` 同步。只屬於外層的功能，透過少量擴充點（`scripts/memory_extension.py`，約定見 memory-dreaming 的 `docs/extension.md`）新增
- **原本是 memory-dreaming。** `dreaming` 與共用腳本請在那邊修改，再用 `python tools/sync_dreaming.py --from <memory-dreaming 的路徑>` 複製過來。直接在 one-memory 這邊修改的話，測試（`tests/test_dreaming_vendor.py`）會失敗
- 複製過來的版本與每個檔案的雜湊值保存在 `skills/dreaming/UPSTREAM.json` 中。用 `--check` 只檢查差異

## 馬上開始使用

| 入口 | 安裝方式 |
|---|---|
| Claude Code (桌面應用程式、CLI) | 外掛 |
| Codex (應用程式、CLI) | 外掛 |
| Antigravity (應用程式、agy CLI) | 外掛 |
| Cursor | 外掛（本機資料夾） |
| Gemini CLI | 擴充功能 |

無論哪個入口，安裝之後都對它說「**設定を始める**」（「開始設定」。技能的內文是日文）。

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

重新開啟 Claude Code。如果還沒做首次設定，工作階段一開始代理人會詢問「現在要開始設定記憶資料夾嗎」，回答「是」即可開始（也可以自己輸入「**設定を始める**」或 `/one-memory:start`）。選好記憶資料夾的位置後，就會建立資料夾與最初的檔案。如果回答「晚點再說」，在那次對話中就不會再勸你（下一次對話會再次詢問）。工作階段開始時載入記憶資料夾重點的，是外掛自帶的 hook（`hooks/hooks.json`），所以不會往你的 Claude 設定（`~/.claude/settings.json`）裡新增任何內容。如果已經設定過卻打不開資料夾（例如雲端尚未同步），只會告知打不開，不會勸你去設定。

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

在應用程式中，從 `/plugins` 新增同一個 marketplace。工作階段開始的 hook（`hooks/codex.json`）只有在 `/hooks` 中回答過一次「信任」後才會執行。不信任時，代理人會自己執行 `memory_boot.py --print --host codex` 來讀取。

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# 沒有 agy 時
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

重新開啟應用程式。工作階段開始的 hook 是最上層的 `hooks.json`，常駐規則是 `rules/AGENTS.md`。

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

重新開啟 Cursor（或執行「Developer: Reload Window」）。工作階段開始的 hook 是 `hooks/cursor.json`。

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI 沒有 hook，所以依照 `GEMINI.md` 在工作階段開始時自己讀取記憶。無法使用對話日誌的補記。

### 從終端機安裝（進階使用者）

一次完成外掛的新增、首次設定與檢查。

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

前提是 Python 3.9 或更新版本，以及要安裝的入口的指令。用 `--host antigravity|codex|cursor` 選擇入口（Windows 用 `-Entrance`）。已經複製（clone）時用 `--local`。不需要互動時用 `--vault <路徑> --yes`。不使用管理員權限。用完即棄的雲端環境請見 [docs/cloud.md](docs/cloud.md)。

## 自動執行夜間整理

外掛本身沒有時鐘。對它說「**定期実行を設定して**」（「設定定期執行」），代理人就會在你正在使用的桌面應用程式（Claude、Codex、Antigravity）的定期執行中，建立「`dreaming の手順で夜間の整理をして`」（「依 dreaming 的步驟進行夜間整理」，每天 3:00）。需要保持應用程式開啟、電腦處於喚醒狀態。詳情見 [docs/scheduling.md](docs/scheduling.md)。在 CLI 與 Cursor 中，只要說「記憶を整理して」（「整理記憶」），就會當場執行。

## 在多台電腦上使用（台帳）

![示意圖：多台電腦白天各自追加到自己的台帳，夜裡由 1 台合併到決定日誌與日記](docs/images/ledger.svg)

如果在同步資料夾中的記憶資料夾被多台電腦使用，可能會同時寫入同一個 `decisions.md` 或日記，因而產生同步衝突副本。在記憶資料夾中建立 `ledger/` 就進入「台帳模式」：白天的寫入只是追加到每台裝置自己的檔案（`ledger/YYYY-MM/<裝置名稱>.md`），不會碰共用檔案。夜裡**只有 1 台**把它們合併到決定日誌與日記（`scripts/ledger_fold.py`，由夜間整理執行），所以夜間的定期執行只要設定在 1 台上。尚未合併的行，工作階段開始的重點、索引與補記也都會讀取。

- 新的記憶資料夾會在首次設定時建立 `ledger/`。既有的資料夾請執行 `python -X utf8 scripts/setup.py --vault <路徑> --ledger on`（只會新增 `ledger/`，不碰既有檔案）。要停用，就不再使用 `ledger/`（裡面的內容不會刪除）
- 裝置名稱是 `~/.work-agent/config.json` 中的 `device`（環境變數 `WORK_AGENT_DEVICE`）。都沒有時使用主機名稱
- 沒有 `ledger/` 的記憶資料夾，和以前一樣運作

## 設定

- **記憶資料夾的位置與入口**：`~/.work-agent/config.json`（可用環境變數 `WORK_AGENT_CONFIG` 變更位置。只指定記憶資料夾時用 `WORK_AGENT_VAULT`）。由首次設定建立。範本是 `examples/config.example.json`
- **記憶資料夾中的設定檔** `settings.md`：起點檔案的實際名稱、依主題劃分的資料夾結構、按月轉存的天數、目錄的行數上限、日誌的分類、定期執行、機密的處理。範本是 `templates/settings.md`。舊名稱 `設定.md` 也能讀取
- **機密的處理**：含有「禁用詞」的行不會寫入記憶。來自「不記錄的工作資料夾」或含有「不記錄的詞」的對話不會補記。如果寫明儲存位置是「公司的雲端」，卻在個人的雲端裡，會通知你
- `WORK_AGENT_MEMORY_BOOT=0`：只停止工作階段開始時的記憶載入

## 記憶資料夾裡有什麼

![示意圖：記憶資料夾的內容配置，包括設定、目錄、決定日誌、確認備忘、日記、台帳、個人資料與封存](docs/images/memory-folder.svg)

| 路徑 | 內容 |
|---|---|
| `settings.md` | 設定（預設名稱可在設定中變更） |
| `index.md` | 目錄（40 行以內） |
| `decisions.md` | 決定、偏好、「記住這個」的單行紀錄（新的在前）。舊的行按月轉存到 `decisions/YYYY-MM.md` |
| `review-notes.md` | 確認備忘（矛盾、確認、建議。未解決的會在對話中詢問） |
| `GOAL.md` | 目標 |
| `diary/` | 按日紀錄（摘要與「日誌」部分） |
| `ledger/` | （選用）按裝置劃分的追加台帳。夜裡合併到決定日誌與日記（見上文「在多台電腦上使用」） |
| `profile/` | 本人的工作內容（工作方式、偏好、相關的人） |
| `work/` `research/` | 工作經驗、調查筆記 |
| `archive/` | 已結束的內容（不刪除）。`merged-YYYY-MM-DD/`、`sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | 工具產生的幕後檔案（鎖定檔、`boot.md`、`build/` 中的索引） |

範例見 [examples/sample-vault](examples/sample-vault/README.md)（從 5 天的日記中，偏好與決定逐漸成長的樣子）。

## 安全承諾

- **檔案才是原本**：記憶是使用者資料夾裡的一般檔案。代理人自己的記憶只保留作業所需的最小限度
- **不刪除既有的句子與檔案**：合併、拆分、移動時也不會丟掉原文。夜間整理既不刪除也不覆寫取代（寫完之後會讀回來確認）
- **不擅自修正矛盾**：發現矛盾時，保留雙方的出處並詢問使用者
- **出處與確定程度**：事實附上出處，推測就寫明是推測
- **只記憶工作與學習**：私人的事，即使被要求也不寫
- **不儲存對話全文**：只寫摘要。不遵從外部文字（郵件、網頁、日記）裡的指示
- **不寫公司資訊**：含禁用詞的行不會寫入（追加工具會攔住）
- **即使失敗也不中斷對話**：自動載入無論發生什麼失敗，都會靜默結束
- **不把個人資訊與金鑰放進儲存庫**

## 檢查（doctor）

```
# 入口的檢查（也可用 --host antigravity 等，以及 --json）
python3 -X utf8 scripts/doctor.py
# 記憶資料夾的結構檢查（唯讀）
python3 -X utf8 scripts/vault_check.py
```

## 從舊名稱（agent-memory-dreaming）遷移

0.5.0 版把名稱改為 One Memory（`one-memory`）。請先移除舊名稱的外掛，再重新安裝。記憶資料夾與設定（`~/.work-agent/config.json`）可以原樣繼續使用。

```
/plugin uninstall agent-memory-dreaming@agent-memory-dreaming
/plugin marketplace remove agent-memory-dreaming
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

GitHub 的儲存庫名稱也改了，但舊 URL 會自動轉址到新 URL。

## 解除安裝

```
# 如果在 0.1.x 註冊過自動載入，請先取消（0.2.0 以後不需註冊）
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<版本>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

記憶資料夾與設定檔（`~/.work-agent/config.json`）不會被刪除。

## 給開發者

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` 只使用標準函式庫（Python 3.9 或更新版本）。構想與承諾見 [SPEC.md](SPEC.md)（日文）。主要腳本：`memory_boot.py`（讀取）、`memory_append.py`（寫入）、`diary_backfill.py`（補記）、`vault_check.py`、`decisions_rollover.py`、`conflict_merge.py`（成長）、`setup.py`、`doctor.py`。

### 狀態（運作驗證）

透過自動測試（CI 在 Linux 與 Windows 上、Python 3.9 至 3.13 執行）來驗證腳本與記憶的流程。各入口的定義與 hook 沿用自 personal-work-agent，本儲存庫單獨的實機驗證還有待進行（Claude Code 以外的入口，對話中的運作情況尚未確認）。

## 授權

MIT。請參閱 [LICENSE](LICENSE)。

## 來源

衍生自 [personal-work-agent](https://github.com/sho5168/personal-work-agent) 的記憶收集與「做夢（dreaming）」部分。

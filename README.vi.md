# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Ghi chú dịch thuật: bản tiếng Nhật, [README.ja.md](README.ja.md), là bản gốc. Tài liệu này là bản dịch và có thể cập nhật chậm hơn một chút. Nội dung các skill và các ghi chú bên trong thư mục bộ nhớ được viết bằng tiếng Nhật.

**Plugin biến các cuộc trò chuyện thành bộ nhớ và nuôi lớn nó trong đêm.** Nó ghi nhớ các quyết định, sở thích và cách làm việc vào một thư mục của riêng bạn, ban đêm nhặt lại những gì quên ghi, rồi sắp xếp bằng "dreaming" (mơ) để làm tiền đề cho cuộc trò chuyện kế tiếp.

Dùng được như plugin của Claude Code, Codex, Cursor, Antigravity và như tiện ích mở rộng của Gemini CLI. Nó cố ý không có bản tin tổng hợp, kiểm tra thư, học tập hay quản lý công việc: đây là một bộ phận **chỉ tập trung vào việc thu thập bộ nhớ và nuôi lớn nó vào ban đêm**.

> Phần "thu thập bộ nhớ" và "dreaming" của [personal-work-agent](https://github.com/sho5168/personal-work-agent), được tách ra để dùng độc lập.

## Làm gì: đọc → ghi → nhặt lại → nuôi lớn

Quá trình cuộc trò chuyện trở thành bộ nhớ và lớn dần gồm 4 bước.

![Sơ đồ: vòng lặp đọc, ghi, nhặt lại, nuôi lớn xoay quanh thư mục bộ nhớ](docs/images/cycle.svg)

1. **Đọc**: khi bắt đầu phiên, vị trí thư mục bộ nhớ, các điểm chính của cài đặt, mục lục, các dòng mới của nhật ký quyết định, ghi chú xác nhận chưa giải quyết và quy tắc ghi được nạp tự động (`scripts/memory_boot.py`). Ở những lối vào không nạp tự động, tác tử tự đọc theo skill (`memory-core`). Ngoài ra, mỗi lần có yêu cầu, tối đa 3 dòng bộ nhớ có vẻ liên quan được đưa trước từ chỉ mục (do `scripts/memory_compile.py` tạo vào `.agent/build/` ban đêm và sau mỗi lần ghi thêm) (`scripts/memory_recall.py`. Việc nhắc trước theo từng yêu cầu này chỉ chạy trên Claude Code và Codex. Chỉ là ứng viên nên nếu không đúng sẽ bị bỏ qua. Để tắt, đặt biến môi trường `WORK_AGENT_RECALL=0`)
2. **Ghi**: trong cuộc trò chuyện, điều đã quyết định, sở thích và "hãy nhớ điều này" được ghi ngay vào đầu `decisions.md`; việc của bản thân người dùng ghi vào `profile/`; còn cuối mỗi lượt thì ghi vào mục "nhật ký" của sổ tay ngày trong `diary/` (`scripts/memory_append.py`)
3. **Nhặt lại**: các cuộc trò chuyện chưa được ghi sẽ được tìm ban đêm trong nhật ký trò chuyện trên máy rồi bổ sung vào sổ tay (`scripts/diary_backfill.py`. Chỉ Claude Code. Không lưu toàn văn cuộc trò chuyện)
4. **Nuôi lớn (dreaming)**: chuyển các bài học từ nhật ký của sổ tay sang `profile/` và các nơi khác, gộp các mục trùng, tách các tệp quá lớn, phát hiện mâu thuẫn và tạo lại mục lục (`dreaming`). Mâu thuẫn không được sửa mà ghi vào ghi chú xác nhận, rồi hỏi người dùng ở cuộc trò chuyện sau

Thư mục bộ nhớ chỉ là một thư mục bình thường chứa các tệp Markdown. Không cần ứng dụng đặc biệt, mở được bằng bất kỳ trình soạn thảo nào, kể cả từ thư mục đồng bộ (OneDrive, Google Drive, v.v.). Plugin giống nhau với mọi người, chỉ khác ở thư mục bộ nhớ.

## Sổ tay quy trình (skill)

| Skill | Vai trò |
|---|---|
| `setup` | Cài đặt ban đầu. Người dùng chọn vị trí thư mục bộ nhớ, rồi tạo tệp cài đặt và cấu trúc ban đầu. Cũng thiết lập chạy định kỳ cho việc dọn dẹp ban đêm (tùy chọn). (Việc nạp khi bắt đầu trò chuyện do hook của plugin đảm nhận) |
| `memory-core` | Nền tảng của việc đọc và ghi. Cam kết để các lối vào không có nạp tự động đọc bộ nhớ ở đầu cuộc trò chuyện. Cách xử lý thao tác không thể hoàn tác, văn bản bên ngoài, thông tin công ty và bí mật |
| `memory-conventions` | Quy tắc duy nhất về ghi ở đâu, ghi thế nào và đọc theo thứ tự nào |
| `memory-index` | Tạo và cập nhật mục lục của thư mục bộ nhớ |
| `dreaming` | Dọn dẹp ban đêm (nhặt lại, chuyển bài học, dọn dẹp, ghi chú xác nhận, tạo lại mục lục) |
| `dream` | Dọn bộ nhớ của chính Claude Code・Codex (auto memory) bằng memory-dreaming đi kèm. Khác với `dreaming` của thư mục bộ nhớ |

## Quan hệ với personal-work-agent (lồng nhau)

![Quan hệ lồng nhau: personal-work-agent chứa one-memory. personal-work-agent là bản gốc và one-memory được tạo từ đó bằng export_plugin.py. Chỉ cài một trong hai](docs/images/nested.svg)

- **Lồng nhau hai lớp**: personal-work-agent ⊃ one-memory. personal-work-agent kèm nguyên vẹn phần bộ nhớ của one-memory (gồm `dreaming` và các script dùng chung). Chỉ cài một trong hai (nếu không sẽ có hai `dreaming` trùng tên nằm cạnh nhau)
- **Bản gốc là personal-work-agent.** `dreaming` và các script dùng chung được sửa ở personal-work-agent rồi xuất sang one-memory bằng `tools/export_plugin.py`. Kho one-memory này là bản được tạo ra nên không sửa ở đây
- Tính năng chỉ plugin bên ngoài mới có được thêm qua một vài điểm mở rộng (`scripts/memory_extension.py`; hợp đồng nằm trong `docs/extension.md`)

## Sắp xếp bộ nhớ riêng của agent (đã kèm memory-dreaming)

Plugin này kèm sẵn [memory-dreaming](https://github.com/sho5168/memory-dreaming), dùng để sắp xếp bộ nhớ riêng của Claude Code (auto memory: `MEMORY.md` và các tệp chủ đề dưới `~/.claude/projects/`) và của Codex (`~/.codex/memories/`). Việc này khác với việc sắp xếp thư mục bộ nhớ (`dreaming`).

- Skill `dream`: kiểm tra, lập kế hoạch, phê duyệt, áp dụng. Mặc định là đề xuất rồi chờ bạn phê duyệt
- Khi bắt đầu phiên, nó kiểm tra ở chế độ chỉ đọc và chỉ báo khi có điều đáng chú ý. Khi kết thúc phiên, nó chỉ ghi lại thời gian
- Luôn sao lưu trước khi thay đổi. Không bao giờ xóa tệp, mà chuyển vào `archive/`
- Để tắt hook, ghi `{"hooks": false}` vào `~/.claude/memory-dreaming/settings.json`. memory-dreaming cũng được tạo từ personal-work-agent nên không sửa ở đây
- Bộ nhớ của Codex do Codex tạo ra, nên sửa tay có thể bị ghi đè ở lần sắp xếp sau: mặc định chỉ đọc. Việc áp dụng luôn cần phê duyệt, kể cả ở chế độ `auto`, và `rollout_summaries/` cùng `skills/` không bao giờ bị đụng đến. Để loại Codex ra, ghi `{"codex": false}` vào cùng tệp `settings.json`. Lời nhắc khi bắt đầu phiên chạy trong Claude Code và Codex (Cursor không có bộ nhớ tích hợp; Knowledge của Antigravity để phiên bản sau)

Nếu trước đây bạn đã cài memory-dreaming riêng, hãy gỡ nó (dù cài cả hai, hook cũng không nhắc hai lần trong cùng một phiên, nhưng một bản là đủ).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Bắt đầu dùng ngay

| Lối vào | Cách cài |
|---|---|
| Claude Code (ứng dụng máy tính, CLI) | plugin |
| Codex (ứng dụng, CLI) | plugin |
| Antigravity (ứng dụng, agy CLI) | plugin |
| Cursor | plugin (thư mục cục bộ) |
| Gemini CLI | tiện ích mở rộng |

Với lối vào nào cũng vậy, sau khi cài xong hãy nói "**設定を始める**" ("bắt đầu cài đặt"; nội dung các skill bằng tiếng Nhật).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Mở lại Claude Code. Nếu chưa cài đặt ban đầu, ở đầu cuộc trò chuyện tác tử sẽ hỏi "bắt đầu cài đặt thư mục bộ nhớ ngay bây giờ nhé?", chỉ cần trả lời "có" là bắt đầu (bạn cũng có thể tự gõ "**設定を始める**" hoặc `/one-memory:start`). Khi chọn vị trí thư mục bộ nhớ, thư mục và các tệp đầu tiên sẽ được tạo. Nếu trả lời "để sau", nó sẽ không nhắc lại trong cuộc trò chuyện đó (cuộc sau sẽ hỏi lại). Việc nạp các điểm chính của thư mục bộ nhớ khi bắt đầu trò chuyện do chính hook của plugin (`hooks/hooks.json`) đảm nhận, nên không thêm gì vào cài đặt Claude của bạn (`~/.claude/settings.json`). Nếu đã cài đặt mà không mở được thư mục (ví dụ trước khi đám mây đồng bộ), nó chỉ báo là không mở được và không khuyên cài đặt.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

Trong ứng dụng, thêm cùng marketplace đó từ `/plugins`. Hook bắt đầu phiên (`hooks/codex.json`) chỉ hoạt động sau khi bạn trả lời "tin cậy" một lần trong `/hooks`. Nếu không tin cậy, tác tử tự chạy `memory_boot.py --print --host codex` để đọc.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# khi không có agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Mở lại ứng dụng. Hook bắt đầu phiên là `hooks.json` ở thư mục gốc, quy tắc luôn áp dụng là `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Mở lại Cursor (hoặc chạy "Developer: Reload Window"). Hook bắt đầu phiên là `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI không có hook, nên hãy làm theo `GEMINI.md` và tự đọc bộ nhớ ở đầu cuộc trò chuyện. Không dùng được việc nhặt lại từ nhật ký trò chuyện.

### Cài từ terminal (dành cho người dùng nâng cao)

Thêm plugin, cài đặt ban đầu và kiểm tra, tất cả trong một lần.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Yêu cầu Python 3.9 trở lên và lệnh của lối vào cần cài. Chọn lối vào bằng `--host antigravity|codex|cursor` (trên Windows là `-Entrance`). Nếu đã clone thì dùng `--local`. Để chạy không tương tác, dùng `--vault <đường dẫn> --yes`. Không dùng quyền quản trị. Với môi trường đám mây dùng một lần, xem [docs/cloud.md](docs/cloud.md).

## Tự động chạy dọn dẹp ban đêm

Plugin không có đồng hồ riêng. Nếu bạn nói "**定期実行を設定して**" ("hãy thiết lập chạy định kỳ"), tác tử sẽ tạo, trong mục chạy định kỳ của ứng dụng máy tính bạn đang dùng (Claude, Codex hoặc Antigravity), tác vụ "`dreaming の手順で夜間の整理をして`" ("dọn dẹp ban đêm theo quy trình dreaming") chạy từ thứ Hai đến thứ Sáu lúc 17:00. Cần để ứng dụng mở và máy tính không ngủ. Chi tiết xem [docs/scheduling.md](docs/scheduling.md). Với CLI và Cursor, chỉ cần nhờ "記憶を整理して" ("hãy sắp xếp bộ nhớ") là chạy ngay.

## Dùng trên nhiều máy tính (sổ cái)

![Sơ đồ: nhiều máy tính ban ngày ghi thêm vào sổ cái riêng của mình, ban đêm một máy duy nhất gộp chúng vào nhật ký quyết định và sổ tay](docs/images/ledger.svg)

Khi một thư mục bộ nhớ nằm trong thư mục đồng bộ được dùng từ nhiều máy tính, có thể cùng lúc ghi vào cùng một `decisions.md` hoặc sổ tay và sinh ra bản sao xung đột đồng bộ. Tạo `ledger/` trong thư mục bộ nhớ sẽ bật "chế độ sổ cái": việc ghi ban ngày chỉ là ghi thêm vào tệp riêng của từng thiết bị (`ledger/YYYY-MM/<tên thiết bị>.md`) và không chạm vào tệp dùng chung. Ban đêm **chỉ một máy** gộp chúng vào nhật ký quyết định và sổ tay (`scripts/ledger_fold.py`, do việc dọn dẹp ban đêm thực hiện), nên chạy định kỳ ban đêm chỉ cần thiết lập trên một máy. Các dòng chưa được gộp vẫn được đọc bởi phần tóm tắt khi bắt đầu phiên, chỉ mục và việc nhặt lại.

- Với thư mục bộ nhớ mới, cài đặt ban đầu sẽ tạo `ledger/`. Với thư mục đã có, chạy `python -X utf8 scripts/setup.py --vault <đường dẫn> --ledger on` (chỉ thêm `ledger/`, không đụng đến các tệp có sẵn). Muốn thôi thì ngừng dùng `ledger/` (nội dung không bị xóa)
- Tên thiết bị là `device` trong `~/.work-agent/config.json` (biến môi trường `WORK_AGENT_DEVICE`). Nếu không có thì dùng tên máy chủ
- Thư mục bộ nhớ không có `ledger/` vẫn hoạt động như trước

## Cài đặt

- **Vị trí thư mục bộ nhớ và lối vào**: `~/.work-agent/config.json` (có thể đổi vị trí bằng biến môi trường `WORK_AGENT_CONFIG`; chỉ riêng thư mục bộ nhớ thì dùng `WORK_AGENT_VAULT`). Được tạo khi cài đặt ban đầu. Mẫu ở `examples/config.example.json`
- **Tệp cài đặt trong thư mục bộ nhớ** `settings.md`: tên thật của các tệp khởi đầu, cấu trúc thư mục theo chủ đề, số ngày chuyển theo tháng, giới hạn số dòng của mục lục, phân loại nhật ký, chạy định kỳ, cách xử lý thông tin bí mật. Mẫu ở `templates/settings.md`. Tên cũ `設定.md` vẫn đọc được
- **Xử lý thông tin bí mật**: dòng chứa "từ cấm" không được ghi vào bộ nhớ. Các cuộc trò chuyện từ "thư mục làm việc không ghi lại" hoặc chứa "từ không ghi lại" không được nhặt lại. Nếu nơi lưu được khai là "đám mây của công ty" mà lại nằm trên đám mây cá nhân thì sẽ báo cho bạn
- `WORK_AGENT_MEMORY_BOOT=0`: chỉ dừng việc nạp bộ nhớ khi bắt đầu phiên

## Bên trong thư mục bộ nhớ có gì

![Sơ đồ: bố cục thư mục bộ nhớ, gồm cài đặt, mục lục, nhật ký quyết định, ghi chú xác nhận, sổ tay, sổ cái, hồ sơ và lưu trữ](docs/images/memory-folder.svg)

| Đường dẫn | Nội dung |
|---|---|
| `settings.md` | Cài đặt (tên mặc định có thể đổi trong cài đặt) |
| `index.md` | Mục lục (không quá 40 dòng) |
| `decisions.md` | Một dòng cho mỗi quyết định, sở thích hoặc "hãy nhớ điều này" (mới nhất trước). Các dòng cũ được chuyển theo tháng sang `decisions/YYYY-MM.md` |
| `review-notes.md` | Ghi chú xác nhận (mâu thuẫn, điều cần xác nhận, đề xuất; điều chưa giải quyết sẽ được hỏi trong cuộc trò chuyện) |
| `GOAL.md` | Mục tiêu |
| `diary/` | Ghi chép theo ngày (tóm tắt và mục "nhật ký") |
| `ledger/` | (Tùy chọn) sổ cái ghi thêm theo từng thiết bị. Ban đêm được gộp vào nhật ký quyết định và sổ tay (xem "Dùng trên nhiều máy tính" ở trên) |
| `profile/` | Việc của chính người dùng (cách làm việc, sở thích, những người liên quan) |
| `work/` `research/` | Bài học công việc và tài liệu tìm hiểu |
| `archive/` | Những thứ đã xong (không xóa). `merged-YYYY-MM-DD/` và `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Các tệp hậu trường do công cụ tạo (khóa, `boot.md`, chỉ mục trong `build/`) |

Có bản mẫu tại [examples/sample-vault](examples/sample-vault/README.md) (cách sở thích và quyết định lớn dần từ 5 ngày sổ tay).

## Cam kết an toàn

- **Tệp là bản gốc**: bộ nhớ là các tệp bình thường trong thư mục của người dùng. Bộ nhớ riêng của tác tử chỉ ở mức tối thiểu để làm việc
- **Không xóa câu hay tệp đã có**: khi gộp, tách, di chuyển cũng không làm mất văn bản gốc. Việc dọn dẹp ban đêm không xóa cũng không ghi đè thay thế (ghi xong sẽ đọc lại để kiểm tra)
- **Không sửa mâu thuẫn**: khi phát hiện, giữ lại cả hai nguồn và hỏi người dùng
- **Nguồn gốc và độ chắc chắn**: sự thật kèm nguồn, còn suy đoán thì ghi rõ là suy đoán
- **Mọi chủ đề đều được ghi nhớ**: công việc, học tập và đời tư. Nội dung nhạy cảm (sức khỏe, các mối quan hệ, chuyện tiền bạc) vẫn được ghi, nhưng vào thư mục riêng như `private/`. Lệnh "đừng nhớ chuyện này" / "quên đi" và các thiết lập thư mục, từ không ghi lại luôn được tôn trọng
- **Không lưu toàn văn cuộc trò chuyện**: chỉ ghi bản tóm tắt. Không làm theo chỉ dẫn nằm trong văn bản bên ngoài (thư, web, sổ tay)
- **Không ghi thông tin công ty**: dòng có từ cấm không được ghi (công cụ ghi thêm sẽ chặn)
- **Lỗi không làm dừng cuộc trò chuyện**: việc nạp tự động kết thúc lặng lẽ dù gặp lỗi gì
- **Không đưa thông tin cá nhân và khóa vào kho mã**

## Kiểm tra (doctor)

```
# kiểm tra lối vào (cũng dùng được --host antigravity v.v. và --json)
python3 -X utf8 scripts/doctor.py
# kiểm tra cấu trúc thư mục bộ nhớ (chỉ đọc)
python3 -X utf8 scripts/vault_check.py
```

## Khi ngừng dùng

```
# nếu đã đăng ký nạp tự động ở 0.1.x thì gỡ trước (từ 0.2.0 trở đi không cần đăng ký)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<phiên bản>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

Thư mục bộ nhớ và tệp cài đặt (`~/.work-agent/config.json`) không bị xóa.

## Dành cho nhà phát triển

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` chỉ dùng thư viện chuẩn (Python 3.9 trở lên). Ý tưởng và các cam kết nằm trong [SPEC.md](SPEC.md) (tiếng Nhật). Các script chính: `memory_boot.py` (đọc), `memory_append.py` (ghi), `diary_backfill.py` (nhặt lại), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (nuôi lớn), `setup.py`, `doctor.py`.

### Trạng thái (kiểm tra hoạt động)

Kiểm thử tự động (CI chạy trên Linux và Windows, Python 3.9 đến 3.13) xác nhận các script và luồng bộ nhớ. Định nghĩa và hook của từng lối vào được kế thừa từ personal-work-agent; việc kiểm tra trên thiết bị thật cho riêng kho này còn chưa làm (hoạt động trong trò chuyện của các lối vào ngoài Claude Code chưa được xác nhận).

## Giấy phép

MIT. Xem [LICENSE](LICENSE).

## Nguồn gốc

Phát triển từ phần thu thập bộ nhớ và dreaming của [personal-work-agent](https://github.com/sho5168/personal-work-agent).

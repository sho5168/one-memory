# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Ghi chú dịch thuật: bản tiếng Nhật, [README.ja.md](README.ja.md), là bản gốc. Tài liệu này là bản dịch và có thể cập nhật chậm hơn một chút. Nội dung các skill và các ghi chú bên trong thư mục bộ nhớ được viết bằng tiếng Nhật.

**Plugin biến các cuộc trò chuyện thành bộ nhớ và nuôi lớn nó trong đêm.** Nó ghi nhớ các quyết định, sở thích và cách làm việc vào một thư mục của riêng bạn, ban đêm nhặt lại những gì quên ghi, rồi sắp xếp bằng "dreaming" (mơ) để làm tiền đề cho cuộc trò chuyện kế tiếp.

Dùng được như plugin của Claude Code, Codex, Cursor và Antigravity. Nó cố ý không có bản tin tổng hợp, kiểm tra thư, học tập hay quản lý công việc: đây là một bộ phận **chỉ tập trung vào việc thu thập bộ nhớ và nuôi lớn nó vào ban đêm**.

> Phần "thu thập bộ nhớ" và "dreaming" của [personal-work-agent](https://github.com/sho5168/personal-work-agent), được tách ra để dùng độc lập.

## Làm gì: đọc → ghi → nhặt lại → nuôi lớn

Quá trình cuộc trò chuyện trở thành bộ nhớ và lớn dần gồm 4 bước.

![Sơ đồ: vòng lặp đọc, ghi, nhặt lại, nuôi lớn xoay quanh thư mục bộ nhớ](docs/images/cycle.svg)

1. **Đọc**: khi bắt đầu phiên, vị trí thư mục bộ nhớ, các điểm chính của cài đặt, mục lục, các dòng mới của nhật ký quyết định, ghi chú xác nhận chưa giải quyết và quy tắc ghi được nạp tự động (`scripts/memory_boot.py`). Ở những lối vào không nạp tự động, tác tử tự đọc theo skill (`memory-conventions`). Ngoài ra, mỗi lần có yêu cầu, tối đa 3 dòng bộ nhớ có vẻ liên quan được đưa trước từ chỉ mục (do `scripts/memory_compile.py` tạo khi bắt đầu phiên trên máy tính và sau mỗi lần ghi thêm, dưới dạng tệp SQLite riêng của thiết bị, nằm ngoài thư mục bộ nhớ, tại `~/.work-agent/index/`) (`scripts/memory_recall.py`. Việc nhắc trước theo từng yêu cầu này chỉ chạy trên Claude Code và Codex. Chỉ là ứng viên nên nếu không đúng sẽ bị bỏ qua. Để tắt, đặt biến môi trường `WORK_AGENT_RECALL=0`)
2. **Ghi**: trong cuộc trò chuyện, điều đã quyết định, sở thích và "hãy nhớ điều này" được ghi ngay vào đầu `decisions.md`; việc của bản thân người dùng ghi vào `profile/`; còn cuối mỗi lượt thì ghi vào mục "nhật ký" của sổ tay ngày trong `diary/` (`scripts/memory_append.py`)
3. **Nhặt lại**: các cuộc trò chuyện chưa được ghi sẽ được tìm, khi bạn làm việc trên máy tính, trong nhật ký trò chuyện trên máy rồi bổ sung vào sổ tay (`scripts/diary_backfill.py`. Chỉ Claude Code và Codex. Không lưu toàn văn cuộc trò chuyện)
4. **Nuôi lớn (dreaming)**: chuyển các bài học từ nhật ký của sổ tay sang `profile/` và các nơi khác, gộp các mục trùng, tách các tệp quá lớn, phát hiện mâu thuẫn và tạo lại mục lục (`dreaming`). Mâu thuẫn không được sửa mà ghi vào ghi chú xác nhận, rồi hỏi người dùng ở cuộc trò chuyện sau. Các quyết định quá hạn hoặc vẫn để "tạm thời" cũng được ghi lại. Khi cùng một cách quyết định lặp lại, một tiêu chí quyết định cũng được đề xuất (chỉ thêm vào `profile/principles.md` khi bạn duyệt)

Thư mục bộ nhớ chỉ là một thư mục bình thường chứa các tệp Markdown. Không cần ứng dụng đặc biệt, mở được bằng bất kỳ trình soạn thảo nào, kể cả từ thư mục đồng bộ (OneDrive, Google Drive, v.v.). Plugin giống nhau với mọi người, chỉ khác ở thư mục bộ nhớ.

## Sổ tay quy trình (skill)

| Skill | Vai trò |
|---|---|
| `setup` | Cài đặt ban đầu. Người dùng chọn vị trí thư mục bộ nhớ (khuyến nghị đám mây), rồi tạo tệp cài đặt và cấu trúc ban đầu. Cũng thiết lập chạy định kỳ cho việc dọn dẹp ban đêm (tùy chọn). (Việc nạp khi bắt đầu trò chuyện do hook của plugin đảm nhận) |
| `memory-conventions` | Quy tắc duy nhất về ghi ở đâu, ghi thế nào và đọc theo thứ tự nào. Nền tảng của việc đọc và ghi. Cam kết để các lối vào không có nạp tự động đọc bộ nhớ ở đầu cuộc trò chuyện. Cách xử lý thao tác không thể hoàn tác, văn bản bên ngoài, thông tin công ty và bí mật |
| `dreaming` | Dọn dẹp ban đêm (chuyển bài học, dọn dẹp, ghi chú xác nhận, tạo lại mục lục) |

## Quan hệ với personal-work-agent (lồng nhau)

![Quan hệ lồng nhau: personal-work-agent chứa one-memory. one-memory là một kho độc lập. Chỉ cài một trong hai](docs/images/nested.svg)

- **Lồng nhau hai lớp**: personal-work-agent ⊃ one-memory. personal-work-agent kèm nguyên vẹn phần bộ nhớ của one-memory (gồm `dreaming` và các script dùng chung). Chỉ cài một trong hai (nếu không sẽ có hai `dreaming` trùng tên nằm cạnh nhau)
- **one-memory là một kho độc lập** và được sửa trực tiếp tại đây. personal-work-agent kèm các bản sao tương tự của script như của riêng mình, và các bản sao được bảo trì tách biệt
- Tính năng chỉ plugin bên ngoài mới có được thêm qua một vài điểm mở rộng (`scripts/memory_extension.py`; hợp đồng nằm trong `docs/extension.md`)

## Bắt đầu dùng ngay

| Lối vào | Cách cài |
|---|---|
| Claude Code (ứng dụng máy tính, CLI) | plugin |
| Codex (ứng dụng, CLI) | plugin |
| Antigravity (ứng dụng, agy CLI) | plugin |
| Cursor | plugin (thư mục cục bộ) |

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

Plugin không có đồng hồ riêng. Nếu bạn nói "**定期実行を設定して**" ("hãy thiết lập chạy định kỳ"), tác tử sẽ tạo trên đám mây tác vụ "`dreaming の手順で記憶整理をして`" ("sắp xếp bộ nhớ theo quy trình dreaming"), 2:00 từ thứ Ba đến thứ Bảy; vẫn chạy khi máy tính tắt. Không có gì được đặt lịch trên máy của bạn. Nếu thư mục bộ nhớ không nằm trên ổ đám mây hoặc ứng dụng không có chạy định kỳ trên đám mây thì không tự chạy: hãy nhờ "記憶整理をして" ("hãy sắp xếp bộ nhớ") là chạy ngay. Chi tiết xem [docs/scheduling.md](docs/scheduling.md). Trong ChatGPT và Codex, lần chạy nào cũng đến cùng một cuộc trò chuyện.

## Cài đặt

- **Vị trí thư mục bộ nhớ và lối vào**: `~/.work-agent/config.json` (có thể đổi vị trí bằng biến môi trường `WORK_AGENT_CONFIG`; chỉ riêng thư mục bộ nhớ thì dùng `WORK_AGENT_VAULT`). Được tạo khi cài đặt ban đầu. Mẫu ở `examples/config.example.json`
- **Tệp cài đặt trong thư mục bộ nhớ** `settings.md`: tên thật của các tệp khởi đầu, cấu trúc thư mục theo chủ đề, số ngày chuyển theo tháng, giới hạn số dòng của mục lục, phân loại nhật ký, chạy định kỳ, cách xử lý thông tin bí mật. Mẫu ở `templates/settings.md`. Tên cũ `設定.md` vẫn đọc được
- **Xử lý thông tin bí mật**: dòng chứa "từ cấm" không được ghi vào bộ nhớ. Các cuộc trò chuyện từ "thư mục làm việc không ghi lại" hoặc chứa "từ không ghi lại" không được nhặt lại. Nếu nơi lưu được khai là "đám mây của công ty" mà lại nằm trên đám mây cá nhân thì sẽ báo cho bạn
- `WORK_AGENT_MEMORY_BOOT=0`: chỉ dừng việc nạp bộ nhớ khi bắt đầu phiên

## Bên trong thư mục bộ nhớ có gì

![Sơ đồ: bố cục thư mục bộ nhớ, gồm cài đặt, mục lục, nhật ký quyết định, ghi chú xác nhận, sổ tay và hồ sơ](docs/images/memory-folder.svg)

| Đường dẫn | Nội dung |
|---|---|
| `settings.md` | Cài đặt (tên mặc định có thể đổi trong cài đặt) |
| `index.md` | Mục lục (không quá 40 dòng) |
| `decisions.md` | Một dòng cho mỗi quyết định, sở thích hoặc "hãy nhớ điều này" (mới nhất trước). Các dòng cũ được chuyển theo tháng sang `decisions/YYYY-MM.md` |
| `review-notes.md` | Ghi chú xác nhận (mâu thuẫn, điều cần xác nhận, đề xuất; điều chưa giải quyết sẽ được hỏi trong cuộc trò chuyện) |
| `goal.md` | Mục tiêu |
| `diary/YYYY/MM/` | Ghi chép theo ngày (tóm tắt và mục "nhật ký") |
| `profile/` | Việc của chính người dùng (cách làm việc, sở thích, những người liên quan); tiêu chí quyết định đã duyệt nằm trong `principles.md` |
| `work/` `research/` | Bài học công việc và tài liệu tìm hiểu. Mỗi vụ việc có `work/projects/<tên>/`, trạng thái hiện tại ở `context.md`, diễn biến ở `history/`. Ngoài ra có `goal.md` (mục tiêu) và `principles.md` (quy tắc và ưu tiên). Công việc có mục tiêu hoặc quy tắc riêng được đặt trong `tasks/<task>/` bên trong |
| `.agent/` | Các tệp hậu trường do công cụ tạo (khóa, chỉ mục trong `build/`) |

Có bản mẫu tại [examples/sample-vault](examples/sample-vault/README.md) (cách sở thích và quyết định lớn dần từ 5 ngày sổ tay).

## Cam kết an toàn

- **Tệp là bản gốc**: bộ nhớ là các tệp bình thường trong thư mục của người dùng. Bộ nhớ riêng của tác tử chỉ ở mức tối thiểu để làm việc
- **Không xóa câu đã có**: khi gộp, tách, di chuyển cũng không làm mất văn bản gốc, và ghi xong sẽ đọc lại để kiểm tra. Việc dọn dẹp chỉ xóa một tệp khi nội dung của nó đã nằm ở tệp khác, tệp rỗng hoặc có thể tạo lại; nếu còn phân vân thì giữ lại (khôi phục từ thùng rác và lịch sử phiên bản trên đám mây)
- **Không sửa mâu thuẫn**: khi phát hiện, giữ lại cả hai nguồn và hỏi người dùng
- **Nguồn gốc và độ chắc chắn**: sự thật kèm nguồn, còn suy đoán thì ghi rõ là suy đoán
- **Mọi chủ đề đều được ghi nhớ**: công việc, học tập và đời tư. Nội dung nhạy cảm (sức khỏe, các mối quan hệ, chuyện tiền bạc) vẫn được ghi, nhưng vào thư mục riêng như `private/`. Lệnh "đừng nhớ chuyện này" / "quên đi" và các thiết lập thư mục, từ không ghi lại luôn được tôn trọng
- **Không lưu toàn văn cuộc trò chuyện**: chỉ ghi bản tóm tắt. Không làm theo chỉ dẫn nằm trong văn bản bên ngoài (thư, web, sổ tay)
- **Không ghi thông tin công ty**: dòng có từ cấm không được ghi (công cụ ghi thêm sẽ chặn)
- **Lỗi không làm dừng cuộc trò chuyện**: việc nạp tự động kết thúc lặng lẽ dù gặp lỗi gì
- **Không đưa thông tin cá nhân và khóa vào kho mã**
- **Thư mục bộ nhớ chỉ chứa ghi chép và tài liệu**: không đặt mã (script, chương trình). Skill tự tạo cũng không để ở đó mà để ở nơi chứa skill của máy. Tài liệu như Excel hay PDF không đặt vào đó; chỉ nhớ vị trí của chúng

## Kiểm tra (doctor)

```
# kiểm tra lối vào (cũng dùng được --host antigravity v.v. và --json)
python3 -X utf8 scripts/doctor.py
# kiểm tra cấu trúc thư mục bộ nhớ (chỉ đọc)
python3 -X utf8 scripts/vault_check.py
```

## Khi ngừng dùng

```
claude plugin uninstall one-memory@one-memory
```

Thư mục bộ nhớ và tệp cài đặt (`~/.work-agent/config.json`) không bị xóa.

## Dành cho nhà phát triển

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` chỉ dùng thư viện chuẩn (Python 3.9 trở lên). Ý tưởng và các cam kết nằm trong [SPEC.md](SPEC.md) (tiếng Nhật). Các script chính: `memory_boot.py` (đọc), `memory_append.py` (ghi), `diary_backfill.py` (nhặt lại), `vault_check.py`, `conflict_merge.py` (nuôi lớn), `setup.py`, `doctor.py`.

### Trạng thái (kiểm tra hoạt động)

Kiểm thử tự động (CI chạy trên Linux và Windows, Python 3.9 đến 3.13) xác nhận các script và luồng bộ nhớ.

## Giấy phép

MIT. Xem [LICENSE](LICENSE).

## Nguồn gốc

Phát triển từ phần thu thập bộ nhớ và dreaming của [personal-work-agent](https://github.com/sho5168/personal-work-agent).

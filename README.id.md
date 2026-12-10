# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Catatan terjemahan: versi bahasa Jepang, [README.ja.md](README.ja.md), adalah naskah aslinya. Dokumen ini adalah terjemahan dan bisa sedikit tertinggal. Isi skill dan catatan di dalam folder memori sendiri ditulis dalam bahasa Jepang.

**Plugin yang mengubah percakapan menjadi memori dan menumbuhkannya sepanjang malam.** Ia mengingat keputusan, preferensi, dan cara kerja di folder milik Anda sendiri, memungut pada malam hari apa yang lupa dicatat, lalu merapikannya dengan "dreaming" (bermimpi) agar menjadi bekal untuk percakapan berikutnya.

Dapat dipakai sebagai plugin Claude Code, Codex, Cursor, dan Antigravity, serta sebagai ekstensi Gemini CLI. Sengaja tidak ada briefing, pemeriksaan email, alat belajar, maupun manajemen tugas: ini komponen yang **hanya fokus mengumpulkan memori dan menumbuhkannya pada malam hari**.

> Bagian "pengumpulan memori" dan "dreaming" dari [personal-work-agent](https://github.com/sho5168/personal-work-agent), dipisahkan agar bisa dipakai sendiri.

## Apa yang dilakukan: baca → tulis → pungut ulang → tumbuhkan

Alur percakapan menjadi memori dan tumbuh terdiri dari empat tahap.

![Diagram: siklus baca, tulis, pungut ulang, dan tumbuhkan di sekitar folder memori](docs/images/cycle.svg)

1. **Baca**: saat sesi dimulai, lokasi folder memori, poin penting pengaturan, daftar isi, baris terbaru log keputusan, catatan konfirmasi yang belum selesai, dan aturan penulisan dimuat otomatis (`scripts/memory_boot.py`). Pada pintu masuk yang tidak memuat otomatis, agen membacanya sendiri mengikuti skill (`memory-core`). Selain itu, pada setiap permintaan, paling banyak 3 baris memori yang tampak terkait diberikan lebih dulu dari indeks (yang dibuat `scripts/memory_compile.py` di `.agent/build/` pada malam hari dan setiap selesai menambah) (`scripts/memory_recall.py`. Pengambilan per permintaan ini hanya berjalan di Claude Code dan Codex. Hanya kandidat, jadi diabaikan bila meleset. Untuk mematikannya, gunakan variabel lingkungan `WORK_AGENT_RECALL=0`)
2. **Tulis**: selama percakapan, hal yang diputuskan, preferensi, dan "ingat ini" ditulis di bagian paling atas `decisions.md`; hal tentang pekerjaan orangnya di `profile/`; dan di akhir setiap giliran, di bagian "log" buku harian di `diary/`, semuanya langsung saat itu juga (`scripts/memory_append.py`)
3. **Pungut ulang**: percakapan yang tidak sempat dicatat dicari pada malam hari dari log percakapan lokal lalu ditambahkan ke buku harian (`scripts/diary_backfill.py`. Hanya Claude Code. Percakapan lengkap tidak disimpan)
4. **Tumbuhkan (dreaming)**: pelajaran dari log buku harian dipindahkan ke `profile/` dan sejenisnya, duplikat digabung, berkas yang terlalu besar dipecah, kontradiksi dideteksi, dan daftar isi dibuat ulang (`dreaming`). Kontradiksi tidak diperbaiki, melainkan ditulis di catatan konfirmasi dan ditanyakan kepada pengguna pada percakapan berikutnya

Folder memori hanyalah folder biasa yang berisi berkas Markdown. Tidak perlu aplikasi khusus; bisa dibuka dengan editor apa pun, termasuk dari folder sinkronisasi (OneDrive, Google Drive, dan sebagainya). Plugin-nya sama untuk semua orang; yang berbeda hanya folder memorinya.

## Panduan prosedur (skill)

| Skill | Peran |
|---|---|
| `setup` | Pengaturan awal. Pengguna memilih lokasi folder memori, lalu berkas pengaturan dan struktur awal dibuat. Juga mengatur eksekusi terjadwal untuk perapian malam hari (opsional). (Pemuatan di awal percakapan dilakukan oleh hook plugin) |
| `memory-core` | Dasar membaca dan menulis. Janji agar pintu masuk tanpa pemuatan otomatis membaca memori di awal percakapan. Penanganan tindakan yang tidak bisa dibatalkan, teks dari luar, informasi perusahaan, dan rahasia |
| `memory-conventions` | Satu-satunya aturan tentang menulis di mana, menulis bagaimana, dan membaca dalam urutan apa |
| `memory-index` | Membuat dan memperbarui daftar isi folder memori |
| `dreaming` | Perapian malam hari (pungut ulang, memindahkan pelajaran, bersih-bersih, catatan konfirmasi, membuat ulang daftar isi) |
| `dream` | Merapikan memori Claude Code・Codex sendiri (auto memory) lewat memory-dreaming yang disertakan. Berbeda dari `dreaming` untuk folder memori |

## Hubungan dengan personal-work-agent (bersarang)

![Hubungan bersarang: personal-work-agent berisi one-memory. personal-work-agent adalah sumber utama dan one-memory dihasilkan darinya dengan export_plugin.py. Pasang hanya salah satu dari keduanya](docs/images/nested.svg)

- **Bersarang dua tingkat**: personal-work-agent ⊃ one-memory. personal-work-agent menyertakan bagian memori one-memory apa adanya (termasuk `dreaming` dan skrip bersama). Pasang hanya salah satu dari keduanya (jika tidak, ada dua `dreaming` bernama sama berdampingan)
- **Sumber utama adalah personal-work-agent.** `dreaming` dan skrip bersama diperbaiki di personal-work-agent lalu diekspor ke one-memory dengan `tools/export_plugin.py`. Repositori one-memory ini dihasilkan, jadi tidak diubah di sini
- Fitur yang hanya dimiliki plugin luar ditambahkan lewat beberapa titik ekstensi (`scripts/memory_extension.py`; kontraknya ada di `docs/extension.md`)

## Merapikan memori milik agen sendiri (sudah termasuk memory-dreaming)

Plugin ini menyertakan [memory-dreaming](https://github.com/sho5168/memory-dreaming), yang merapikan memori milik Claude Code sendiri (auto memory: `MEMORY.md` dan berkas topik di bawah `~/.claude/projects/`) serta memori Codex (`~/.codex/memories/`). Ini berbeda dari merapikan folder memori (`dreaming`).

- Skill `dream`: periksa, rencanakan, setujui, terapkan. Secara bawaan ia mengusulkan lalu menunggu persetujuan Anda
- Saat sesi dimulai ia melakukan pemeriksaan baca-saja dan hanya memberi tahu bila ada yang perlu diperhatikan. Saat sesi berakhir ia hanya mencatat waktu
- Selalu membuat cadangan sebelum mengubah apa pun. Tidak pernah menghapus berkas, melainkan memindahkannya ke `archive/`
- Untuk mematikan hook, tulis `{"hooks": false}` di `~/.claude/memory-dreaming/settings.json`. memory-dreaming juga dihasilkan dari personal-work-agent dan tidak diubah di sini
- Memori Codex dibuat oleh Codex, jadi suntingan manual bisa tertimpa pada perapian berikutnya: bawaannya hanya membaca. Penerapan selalu butuh persetujuan, bahkan dalam `auto`, dan `rollout_summaries/` serta `skills/` tidak pernah disentuh. Untuk mengecualikan Codex, tulis `{"codex": false}` di `settings.json` yang sama. Pengingat saat sesi dimulai berjalan di Claude Code dan Codex (Cursor tidak punya memori bawaan; Knowledge Antigravity menyusul di versi berikutnya)

Jika sebelumnya Anda memasang memory-dreaming tersendiri, hapus pemasangannya (meski keduanya terpasang, hook tidak memberi tahu dua kali dalam sesi yang sama, tetapi satu salinan sudah cukup).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Langsung mulai memakai

| Pintu masuk | Cara memasang |
|---|---|
| Claude Code (aplikasi desktop, CLI) | plugin |
| Codex (aplikasi, CLI) | plugin |
| Antigravity (aplikasi, agy CLI) | plugin |
| Cursor | plugin (folder lokal) |
| Gemini CLI | ekstensi |

Di pintu masuk mana pun, setelah dipasang, ucapkan "**設定を始める**" ("mulai pengaturan"; isi skill dalam bahasa Jepang).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Buka ulang Claude Code. Jika pengaturan awal belum dilakukan, di awal percakapan agen akan bertanya "mulai pengaturan folder memori sekarang?"; cukup jawab "ya" (Anda juga bisa mengetik sendiri "**設定を始める**" atau `/one-memory:start`). Setelah Anda memilih lokasi folder memori, folder dan berkas pertama dibuat. Jika dijawab "nanti", ia tidak akan menawarkan lagi dalam percakapan itu (akan bertanya lagi di percakapan berikutnya). Pemuatan poin penting folder memori di awal percakapan dilakukan oleh hook milik plugin itu sendiri (`hooks/hooks.json`), sehingga tidak ada yang ditambahkan ke pengaturan Claude Anda (`~/.claude/settings.json`). Jika pengaturan sudah selesai tetapi folder tidak bisa dibuka (misalnya sebelum cloud tersinkron), ia hanya memberi tahu bahwa folder tidak bisa dibuka dan tidak menyarankan pengaturan.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

Di aplikasi, tambahkan marketplace yang sama dari `/plugins`. Hook awal sesi (`hooks/codex.json`) hanya berjalan setelah Anda menjawab "percaya" sekali di `/hooks`. Jika tidak dipercaya, agen menjalankan sendiri `memory_boot.py --print --host codex` untuk membaca.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# jika tidak ada agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Buka ulang aplikasi. Hook awal sesi adalah `hooks.json` di tingkat paling atas, dan aturan permanen adalah `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Buka ulang Cursor (atau jalankan "Developer: Reload Window"). Hook awal sesi adalah `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI tidak punya hook, jadi ikuti `GEMINI.md` dan baca sendiri memori di awal percakapan. Pungut ulang dari log percakapan tidak tersedia.

### Memasang dari terminal (untuk pengguna mahir)

Menambahkan plugin, melakukan pengaturan awal, dan pemeriksaan sekaligus.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Prasyaratnya Python 3.9 atau lebih baru dan perintah dari pintu masuk tempat memasang. Pilih pintu masuk dengan `--host antigravity|codex|cursor` (di Windows `-Entrance`). Jika sudah di-clone, gunakan `--local`. Tanpa interaksi, gunakan `--vault <path> --yes`. Hak administrator tidak dipakai. Untuk lingkungan cloud sekali pakai, lihat [docs/cloud.md](docs/cloud.md).

## Menjalankan perapian malam hari secara otomatis

Plugin tidak punya jam sendiri. Jika Anda berkata "**定期実行を設定して**" ("atur eksekusi terjadwal"), agen akan membuat, pada eksekusi terjadwal aplikasi desktop yang sedang Anda pakai (Claude, Codex, atau Antigravity), tugas "`dreaming の手順で夜間の整理をして`" ("lakukan perapian malam hari dengan prosedur dreaming") setiap hari kerja (Senin sampai Jumat) pukul 17:00. Aplikasi harus tetap terbuka dan PC tetap menyala. Detailnya di [docs/scheduling.md](docs/scheduling.md). Di CLI dan Cursor, cukup minta "記憶を整理して" ("rapikan memori") dan langsung berjalan.

## Dipakai di beberapa PC (buku besar)

![Diagram: beberapa PC menambah ke buku besarnya sendiri pada siang hari, lalu pada malam hari satu mesin menggabungkannya ke log keputusan dan buku harian](docs/images/ledger.svg)

Jika folder memori di folder sinkronisasi dipakai dari beberapa PC, berkas `decisions.md` atau buku harian yang sama bisa tertulis bersamaan dan muncul salinan konflik sinkronisasi. Dengan membuat `ledger/` di folder memori, "mode buku besar" aktif: penulisan siang hari hanya berupa penambahan ke berkas milik masing-masing perangkat (`ledger/YYYY-MM/<nama perangkat>.md`) dan tidak menyentuh berkas bersama. Pada malam hari **hanya satu mesin** yang menggabungkannya ke log keputusan dan buku harian (`scripts/ledger_fold.py`, dilakukan oleh perapian malam hari), sehingga eksekusi terjadwal malam hari cukup diatur di satu mesin. Baris yang belum digabung tetap dibaca oleh ringkasan awal sesi, indeks, dan pungut ulang.

- Pengaturan awal membuat `ledger/` untuk folder memori baru. Untuk folder yang sudah ada, jalankan `python -X utf8 scripts/setup.py --vault <path> --ledger on` (hanya menambah `ledger/`; berkas yang ada tidak disentuh). Untuk berhenti, cukup berhenti memakai `ledger/` (isinya tidak dihapus)
- Nama perangkat adalah `device` di `~/.work-agent/config.json` (variabel lingkungan `WORK_AGENT_DEVICE`). Jika tidak ada, dipakai nama host
- Folder memori tanpa `ledger/` bekerja seperti biasa

## Pengaturan

- **Lokasi folder memori dan pintu masuk**: `~/.work-agent/config.json` (lokasi dapat diubah dengan variabel lingkungan `WORK_AGENT_CONFIG`; khusus folder memori, `WORK_AGENT_VAULT`). Dibuat saat pengaturan awal. Templatnya ada di `examples/config.example.json`
- **Berkas pengaturan di dalam folder memori** `settings.md`: nama sebenarnya berkas titik awal, susunan folder per tema, jumlah hari pemindahan bulanan, batas jumlah baris daftar isi, klasifikasi log, eksekusi terjadwal, penanganan hal rahasia. Templatnya ada di `templates/settings.md`. Nama lama `設定.md` juga terbaca
- **Penanganan hal rahasia**: baris yang berisi "kata terlarang" tidak ditulis ke memori. Percakapan dari "folder kerja yang tidak dicatat" atau yang berisi "kata yang tidak dicatat" tidak dipungut ulang. Jika tempat penyimpanan dinyatakan "cloud perusahaan" tetapi berada di cloud pribadi, Anda diberi tahu
- `WORK_AGENT_MEMORY_BOOT=0`: hanya menghentikan pemuatan memori di awal sesi

## Isi folder memori

![Diagram: tata letak folder memori, berisi pengaturan, daftar isi, log keputusan, catatan konfirmasi, buku harian, buku besar, profil, dan arsip](docs/images/memory-folder.svg)

| Path | Isi |
|---|---|
| `settings.md` | Pengaturan (nama bawaan dapat diubah di pengaturan) |
| `index.md` | Daftar isi (paling banyak 40 baris) |
| `decisions.md` | Satu baris untuk setiap keputusan, preferensi, atau "ingat ini" (terbaru lebih dulu). Baris lama dipindahkan per bulan ke `decisions/YYYY-MM.md` |
| `review-notes.md` | Catatan konfirmasi (kontradiksi, hal yang perlu dipastikan, usulan; yang belum selesai ditanyakan dalam percakapan) |
| `GOAL.md` | Tujuan |
| `diary/` | Catatan per hari (ringkasan dan bagian "log") |
| `ledger/` | (Opsional) buku besar penambahan per perangkat. Pada malam hari digabung ke log keputusan dan buku harian (lihat "Dipakai di beberapa PC" di atas) |
| `profile/` | Hal tentang pekerjaan orangnya (cara kerja, preferensi, orang yang terlibat) |
| `work/` `research/` | Pelajaran kerja dan bahan riset |
| `archive/` | Yang sudah selesai (tidak dihapus). `merged-YYYY-MM-DD/` dan `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Berkas pendukung yang dibuat alat (kunci, `boot.md`, indeks di `build/`) |

Contohnya ada di [examples/sample-vault](examples/sample-vault/README.md) (bagaimana preferensi dan keputusan tumbuh dari 5 hari buku harian).

## Janji keamanan

- **Berkas adalah naskah asli**: memori adalah berkas biasa di folder pengguna. Memori milik agen sendiri dibatasi pada keperluan kerja yang minimal
- **Kalimat dan berkas yang ada tidak dihapus**: saat menggabung, memecah, atau memindah, teks aslinya tidak dibuang. Perapian malam hari tidak menghapus maupun menimpa (setelah menulis, ia membaca kembali untuk memeriksa)
- **Kontradiksi tidak diperbaiki**: jika ditemukan, kedua sumber dipertahankan dan pengguna ditanya
- **Sumber dan tingkat kepastian**: fakta diberi sumber, dan dugaan ditulis sebagai dugaan
- **Semua topik diingat**: pekerjaan, pembelajaran, dan kehidupan pribadi. Konten sensitif (kesehatan, hubungan, urusan uang) tetap ditulis, tetapi di folder khusus seperti `private/`. "Jangan ingat ini" / "lupakan" dan pengaturan folder serta kata yang tidak dicatat dihormati
- **Percakapan lengkap tidak disimpan**: yang ditulis hanya ringkasan. Instruksi di dalam teks dari luar (email, web, buku harian) tidak diikuti
- **Informasi perusahaan tidak ditulis**: baris dengan kata terlarang tidak ditulis (alat penambah menghentikannya)
- **Kegagalan tidak menghentikan percakapan**: pemuatan otomatis berakhir diam-diam apa pun kegagalannya
- **Tidak ada data pribadi dan kunci di repositori**

## Pemeriksaan (doctor)

```
# pemeriksaan pintu masuk (juga --host antigravity dll. dan --json)
python3 -X utf8 scripts/doctor.py
# pemeriksaan struktur folder memori (hanya baca)
python3 -X utf8 scripts/vault_check.py
```

## Saat berhenti memakai

```
# jika Anda mendaftarkan pemuatan otomatis di 0.1.x, lepas dulu (dari 0.2.0 tidak perlu didaftarkan)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<versi>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

Folder memori dan berkas pengaturan (`~/.work-agent/config.json`) tidak dihapus.

## Untuk pengembang

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` hanya memakai pustaka standar (Python 3.9 atau lebih baru). Gagasan dan janji ada di [SPEC.md](SPEC.md) (bahasa Jepang). Skrip utama: `memory_boot.py` (baca), `memory_append.py` (tulis), `diary_backfill.py` (pungut ulang), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (tumbuhkan), `setup.py`, `doctor.py`.

### Status (pemeriksaan operasi)

Tes otomatis (CI berjalan di Linux dan Windows, Python 3.9 sampai 3.13) memeriksa skrip dan alur memori. Definisi tiap pintu masuk dan hook diwarisi dari personal-work-agent; pemeriksaan pada perangkat nyata untuk repositori ini secara mandiri masih akan dilakukan (perilaku dalam percakapan pada pintu masuk selain Claude Code belum terkonfirmasi).

## Lisensi

MIT. Lihat [LICENSE](LICENSE).

## Asal-usul

Diturunkan dari bagian pengumpulan memori dan dreaming milik [personal-work-agent](https://github.com/sho5168/personal-work-agent).

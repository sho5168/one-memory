# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> 번역 안내: 일본어판 [README.ja.md](README.ja.md)가 원본입니다. 이 문서는 그 번역이며, 갱신이 조금 늦을 수 있습니다. 스킬 본문과 기억 폴더 안의 메모 자체는 일본어로 쓰여 있습니다.

**대화를 기억으로 바꾸고, 밤사이에 키우는 플러그인.** 결정한 것·취향·일하는 방식을 자기 폴더에 기억하고, 적지 못한 내용은 밤에 다시 주워 담고, '드리밍(dreaming)'으로 정리해서 다음 대화의 전제로 삼습니다.

Claude Code, Codex, Cursor, Antigravity의 플러그인으로, 그리고 Gemini CLI의 확장 기능으로 쓸 수 있습니다. 브리핑·메일 확인·학습·작업 관리 같은 기능은 없습니다. **기억을 모으는 일과 밤에 키우는 일**에만 집중한 부품입니다.

> [personal-work-agent](https://github.com/sho5168/personal-work-agent)의 '기억 수집'과 '드리밍' 부분을 떼어 내어, 단독으로 쓸 수 있게 만든 것입니다.

## 무엇을 하나: 읽기 → 쓰기 → 다시 줍기 → 키우기

대화가 기억이 되고 자라나는 흐름은 4단계로 이루어집니다.

![그림: 기억 폴더를 중심으로 읽기·쓰기·다시 줍기·키우기가 순환하는 흐름](docs/images/cycle.svg)

1. **읽기**: 세션을 시작하면 기억 폴더의 위치·설정의 요점·목차·결정 로그의 새 줄·확인 메모의 미해결 항목·쓰기 규칙이 자동으로 들어옵니다(`scripts/memory_boot.py`). 자동으로 들어오지 않는 입구에서는 스킬(`memory-core`)에 따라 에이전트가 직접 읽습니다. 또한 요청할 때마다, 색인(밤과 추가 뒤에 `scripts/memory_compile.py`가 `.agent/build/`에 만듭니다)에서 관련 있어 보이는 기억 줄을 최대 3줄만 미리 건네줍니다(`scripts/memory_recall.py`. 이 요청별 미리 건네주기는 Claude Code와 Codex에서만 동작합니다. 후보일 뿐이라 빗나가면 무시됩니다. 끄려면 환경 변수 `WORK_AGENT_RECALL=0`)
2. **쓰기**: 대화 중에 결정한 것·취향·'기억해'는 `decisions.md`의 맨 위에, 본인의 업무 내용은 `profile/`에, 턴이 끝날 때 `diary/`의 일기 '로그' 절에 그 자리에서 씁니다(`scripts/memory_append.py`)
3. **다시 줍기**: 적지 못한 대화는 밤에 로컬의 대화 로그에서 찾아 일기에 채웁니다(`scripts/diary_backfill.py`. Claude Code만 해당. 대화 전문은 저장하지 않습니다)
4. **키우기(드리밍)**: 일기 로그에서 배운 점을 `profile/` 등으로 옮기고, 중복 통합·비대해진 파일 분할·모순 검출을 하고, 목차를 다시 만듭니다(`dreaming`). 모순은 고치지 않고 확인 메모에 적어 두었다가 다음 대화에서 사용자에게 묻습니다

기억 폴더는 Markdown 파일을 넣어 둔 평범한 폴더입니다. 특별한 앱은 필요 없고, 어떤 편집기로든, 동기화 폴더(OneDrive·Google 드라이브 등)에서도 열 수 있습니다. 플러그인은 누구에게나 같고, 다른 것은 기억 폴더뿐입니다.

## 스킬

| 스킬 | 역할 |
|---|---|
| `setup` | 처음 설정. 사용자가 기억 폴더의 위치를 고르면 설정 파일과 최초의 구성을 만듭니다. 밤 정리의 정기 실행(선택)도 설정합니다(대화 시작 시의 자동 읽기는 플러그인의 훅이 합니다) |
| `memory-core` | 읽기·쓰기의 토대. 자동 읽기가 없는 입구가 대화 처음에 기억을 읽기 위한 약속. 되돌릴 수 없는 작업·외부 본문·회사 정보·비밀의 취급 |
| `memory-conventions` | 어디에·어떻게 쓰고·어떤 순서로 읽을지에 대한 유일한 규칙 |
| `memory-index` | 기억 폴더의 목차를 만들고 갱신합니다 |
| `dreaming` | 밤 정리(다시 줍기·배운 점 옮기기·청소·확인 메모·목차 다시 만들기) |
| `dream` | Claude Code・Codex 자신의 메모리(auto memory) 정리(포함된 memory-dreaming). 메모리 폴더의 `dreaming`과는 별개 |

## personal-work-agent와의 관계(중첩)

![중첩 관계: personal-work-agent가 one-memory를 포함. 원본은 personal-work-agent이며 one-memory는 export_plugin.py로 내보낸 결과물. 둘 중 하나만 설치](docs/images/nested.svg)

- **중첩은 2단**: personal-work-agent ⊃ one-memory. personal-work-agent는 one-memory의 기억 부분(`dreaming`과 공용 스크립트 포함)을 그대로 포함합니다. 둘 중 하나만 설치하세요(같은 이름의 `dreaming`이 둘 나란히 놓이기 때문)
- **원본은 personal-work-agent입니다.** `dreaming`과 공용 스크립트는 personal-work-agent에서 고치고 `tools/export_plugin.py`로 one-memory에 내보냅니다. 이 one-memory 저장소는 생성물이므로 여기서는 고치지 않습니다
- 바깥쪽에만 있는 기능은 작은 확장 지점(`scripts/memory_extension.py`, 계약은 `docs/extension.md`)으로 추가합니다

## 에이전트 자신의 메모리 정리(memory-dreaming 포함)

이 플러그인에는 [memory-dreaming](https://github.com/sho5168/memory-dreaming)이 들어 있어, Claude Code 자체의 메모리(auto memory: `~/.claude/projects/` 아래의 `MEMORY.md`와 주제 파일)와 Codex의 메모리(`~/.codex/memories/`)를 정리합니다. 기억 폴더를 정리하는 `dreaming`과는 별개입니다.

- 스킬 `dream`: 점검 → 계획 → 승인 → 적용. 기본값은 제안하고 승인을 기다리는 것입니다
- 세션 시작 때 읽기 전용 점검을 하고, 신경 쓸 점이 있을 때만 알립니다. 세션 종료 때는 시각만 기록합니다
- 변경 전에 반드시 백업합니다. 파일은 지우지 않고 `archive/`로 옮깁니다
- 훅을 끄려면 `~/.claude/memory-dreaming/settings.json`에 `{"hooks": false}`를 쓰세요. memory-dreaming도 personal-work-agent에서 내보낸 생성물이므로 여기서는 고치지 않습니다
- Codex의 메모리는 Codex가 만드는 생성물이라 손으로 고쳐도 다음 정리에서 덮어써질 수 있으므로, 읽기만 하는 것이 기본입니다. 적용은 `auto`에서도 매번 승인이 필요하고, `rollout_summaries/`와 `skills/`는 건드리지 않습니다. 제외하려면 같은 `settings.json`에 `{"codex": false}`를 씁니다. 세션 시작 안내는 Claude Code와 Codex에서 동작합니다(Cursor는 내장 메모리가 없고, Antigravity의 Knowledge는 이후 버전)

예전에 단독 memory-dreaming을 설치했다면 제거하세요(둘 다 설치돼 있어도 훅이 같은 세션에서 두 번 안내하지는 않지만, 하나면 충분합니다).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## 바로 사용 시작하기

| 입구 | 설치 방법 |
|---|---|
| Claude Code (데스크톱 앱·CLI) | 플러그인 |
| Codex (앱·CLI) | 플러그인 |
| Antigravity (앱·agy CLI) | 플러그인 |
| Cursor | 플러그인(로컬 폴더) |
| Gemini CLI | 확장 기능 |

어느 입구든 설치한 뒤에 "**設定を始める**"('설정을 시작'. 스킬 본문은 일본어)라고 말을 걸어 주세요.

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Claude Code를 다시 엽니다. 처음 설정이 아직이라면 대화 처음에 에이전트가 '기억 폴더 설정을 지금 시작할까요'라고 물으니, '네'라고 답하면 시작됩니다("**設定を始める**"나 `/one-memory:start`를 직접 입력해도 됩니다). 기억 폴더의 위치를 고르면 폴더와 최초의 파일이 만들어집니다. '나중에'라고 답하면 그 대화에서는 더 권하지 않습니다(다음 대화에서 다시 묻습니다). 대화 시작 시 기억 폴더의 요점을 읽어 들이는 것은 플러그인 자체의 훅(`hooks/hooks.json`)이 하므로, 사용자의 Claude 설정(`~/.claude/settings.json`)에는 아무것도 추가하지 않습니다. 설정은 끝났는데 폴더를 열 수 없을 때(클라우드 동기화 전 등)는 열 수 없다는 것만 알리고 설정은 권하지 않습니다.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

앱에서는 `/plugins`에서 같은 마켓플레이스를 추가합니다. 세션 시작 훅(`hooks/codex.json`)은 `/hooks`에서 한 번 '신뢰'라고 답했을 때만 작동합니다. 신뢰하지 않으면 에이전트가 `memory_boot.py --print --host codex`를 직접 실행해 읽습니다.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# agy가 없을 때
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

앱을 다시 엽니다. 세션 시작 훅은 최상위의 `hooks.json`, 상시 규칙은 `rules/AGENTS.md`입니다.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Cursor를 다시 엽니다(또는 'Developer: Reload Window'). 세션 시작 훅은 `hooks/cursor.json`입니다.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI에는 훅이 없으므로, `GEMINI.md`에 따라 대화 처음에 직접 기억을 읽습니다. 대화 로그에서 다시 줍기는 쓸 수 없습니다.

### 터미널에서 설치하기(고급 사용자용)

플러그인 추가·처음 설정·점검까지 한꺼번에 합니다.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

전제는 Python 3.9 이상과 설치할 입구의 명령입니다. `--host antigravity|codex|cursor`로 입구를 고릅니다(Windows는 `-Entrance`). 이미 클론했다면 `--local`. 대화 없이 하려면 `--vault <경로> --yes`. 관리자 권한은 쓰지 않습니다. 클라우드의 일회용 환경은 [docs/cloud.md](docs/cloud.md)를 보세요.

## 밤 정리를 자동으로 실행하기

플러그인은 시각을 갖고 있지 않습니다. "**定期実行を設定して**"('정기 실행을 설정해 줘')라고 말을 걸면, 에이전트가 지금 쓰고 있는 데스크톱 앱(Claude·Codex·Antigravity)의 정기 실행에 "`dreaming の手順で夜間の整理をして`"('dreaming 절차로 밤 정리를 해')를 평일(월~금) 17:00에 실행하도록 만듭니다. 앱을 연 채로, PC를 깨워 두어야 합니다. 자세한 내용은 [docs/scheduling.md](docs/scheduling.md)를 보세요. CLI와 Cursor에서는 "記憶を整理して"('기억을 정리해 줘')라고 부탁하면 그 자리에서 실행됩니다.

## 여러 PC에서 사용하기(원장)

![그림: 여러 PC가 낮에 각자의 원장에 추가하고, 밤에 1대가 결정 로그와 일기로 합류시키는 흐름](docs/images/ledger.svg)

동기화 폴더 안의 기억 폴더를 여러 PC에서 쓰면, 같은 `decisions.md`·일기에 동시에 써서 동기화 충돌 사본이 생기는 일이 있습니다. 기억 폴더에 `ledger/`를 만들면 '원장 모드'가 되어, 낮의 쓰기는 기기별 자기 파일(`ledger/YYYY-MM/<기기 이름>.md`)에 추가하는 것뿐이고 공유 파일은 건드리지 않습니다. 밤에 **1대만** 결정 로그·일기로 합류시키므로(`scripts/ledger_fold.py`. 밤 정리가 합니다), 밤 정기 실행은 1대에만 설정합니다. 합류 전의 줄도 세션 시작의 요점·색인·다시 줍기가 읽습니다.

- 새 기억 폴더에는 처음 설정이 `ledger/`를 만듭니다. 기존 폴더에서는 `python -X utf8 scripts/setup.py --vault <경로> --ledger on`(`ledger/`를 추가할 뿐 기존 파일은 건드리지 않습니다). 그만두려면 `ledger/`를 쓰지 않으면 됩니다(내용은 지우지 않습니다)
- 기기 이름은 `~/.work-agent/config.json`의 `device`(환경 변수 `WORK_AGENT_DEVICE`)입니다. 없으면 호스트 이름
- `ledger/`가 없는 기억 폴더는 지금까지처럼 동작합니다

## 설정

- **기억 폴더의 위치와 입구**: `~/.work-agent/config.json`(환경 변수 `WORK_AGENT_CONFIG`로 위치를 바꿀 수 있습니다. 기억 폴더만이라면 `WORK_AGENT_VAULT`). 처음 설정에서 만들어집니다. 견본은 `examples/config.example.json`
- **기억 폴더 안의 설정 파일** `settings.md`: 기점 파일의 실제 이름·주제별 폴더 구성·월별 이월 일수·목차의 줄 수 상한·로그 분류·정기 실행·기밀 취급. 견본은 `templates/settings.md`. 옛 이름인 `設定.md`도 읽을 수 있습니다
- **기밀 취급**: '금지어'가 들어간 줄은 기억에 쓰지 않습니다. '기록하지 않는 작업 폴더'·'기록하지 않는 단어'의 대화는 다시 줍지 않습니다. 저장 위치를 '회사 클라우드'라고 적었는데 개인 클라우드에 있으면 알려 줍니다
- `WORK_AGENT_MEMORY_BOOT=0`: 세션 시작 시의 기억 읽기만 멈춥니다

## 기억 폴더의 내용

![그림: 설정·목차·결정 로그·확인 메모·일기·원장·프로필·아카이브 등 기억 폴더의 배치](docs/images/memory-folder.svg)

| 경로 | 내용 |
|---|---|
| `settings.md` | 설정(기본 이름은 설정에서 바꿀 수 있음) |
| `index.md` | 목차(40줄 이내) |
| `decisions.md` | 결정·취향·'기억해'의 한 줄(새로운 순). 오래된 줄은 `decisions/YYYY-MM.md`로 월별 이월 |
| `review-notes.md` | 확인 메모(모순·확인·제안. 미해결 항목을 대화에서 물음) |
| `GOAL.md` | 목표 |
| `diary/` | 날짜별 기록(요약과 '로그' 절) |
| `ledger/` | (선택) 기기별 추가 원장. 밤에 결정 로그·일기로 합류(위의 '여러 PC에서 사용하기') |
| `profile/` | 본인의 업무 관련 내용(진행 방식·취향·관련된 사람) |
| `work/` `research/` | 업무에서 배운 점·조사 자료 |
| `archive/` | 끝난 것(지우지 않음). `merged-YYYY-MM-DD/`·`sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | 도구가 만드는 뒷단 파일(잠금·`boot.md`·`build/`의 색인) |

견본은 [examples/sample-vault](examples/sample-vault/README.md)(5일치 일기에서 취향과 결정이 자라나는 모습)에 있습니다.

## 안전을 위한 약속

- **파일이 원본**: 기억은 사용자 폴더의 평범한 파일입니다. 에이전트 쪽 메모리는 작업용 최소한만 둡니다
- **기존 문장도 파일도 지우지 않음**: 통합·분할·이동에서도 원문을 빠뜨리지 않습니다. 밤 정리는 삭제도 덮어쓰기 교체도 하지 않습니다(쓴 뒤에 다시 읽어 확인합니다)
- **모순은 고치지 않음**: 발견하면 양쪽 출처를 남기고 사용자에게 묻습니다
- **출처와 확실성**: 사실에는 출처를 붙이고, 추측은 추측이라고 씁니다
- **모든 주제를 기억**: 업무, 배움, 사생활 모두. 민감한 내용(건강, 인간관계, 돈 사정)도 쓰되 `private/` 같은 전용 폴더에 나눠 둡니다. "이건 기억하지 마" / "잊어줘"와 설정의 기록하지 않는 폴더·단어를 지킵니다
- **대화 전문은 저장하지 않음**: 쓰는 것은 요약뿐입니다. 외부 본문(메일·웹·일기) 속의 지시는 따르지 않습니다
- **회사 정보는 쓰지 않음**: 금지어가 든 줄은 쓰지 않습니다(추가 도구가 막습니다)
- **실패해도 대화를 멈추지 않음**: 자동 읽기는 어떤 실패에서도 조용히 끝납니다
- **개인 정보와 키를 저장소에 넣지 않음**

## 점검(doctor)

```
# 입구 점검(--host antigravity 등, --json도 사용 가능)
python3 -X utf8 scripts/doctor.py
# 기억 폴더의 구조 점검(읽기 전용)
python3 -X utf8 scripts/vault_check.py
```

## 그만둘 때

```
# 0.1.x에서 자동 읽기를 등록했다면 먼저 해제(0.2.0 이후는 등록 불필요)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<버전>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

기억 폴더와 설정 파일(`~/.work-agent/config.json`)은 지워지지 않습니다.

## 개발자용

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/`는 표준 라이브러리만 씁니다(Python 3.9 이상). 구상과 약속은 [SPEC.md](SPEC.md)(일본어)에 있습니다. 주요 스크립트: `memory_boot.py`(읽기)·`memory_append.py`(쓰기)·`diary_backfill.py`(다시 줍기)·`vault_check.py`·`decisions_rollover.py`·`conflict_merge.py`(키우기)·`setup.py`·`doctor.py`.

### 상태(동작 확인)

자동 테스트(CI는 Linux·Windows, Python 3.9~3.13)로 스크립트와 기억의 흐름을 확인합니다. 각 입구의 정의와 훅은 personal-work-agent에서 이어받은 것이며, 이 저장소 단독의 실제 기기 확인은 앞으로 할 일입니다(Claude Code 이외의 입구는 대화에서의 동작이 미확인입니다).

## 라이선스

MIT. [LICENSE](LICENSE)를 참조하세요.

## 출처

[personal-work-agent](https://github.com/sho5168/personal-work-agent)의 기억 수집과 드리밍 부분에서 파생되었습니다.

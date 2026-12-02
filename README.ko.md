# tmux-auto-rename

<div align="center">

[![CI](https://github.com/yazzang-homelab/tmux-auto-rename/actions/workflows/ci.yml/badge.svg)](https://github.com/yazzang-homelab/tmux-auto-rename/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB.svg)](pyproject.toml)
[![tmux 3.2+](https://img.shields.io/badge/tmux-3.2%2B-1BB91F.svg)](#설치-방법)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-success.svg)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey.svg)](#동작-원리)

[English](README.md) | **한국어**

**추가 LLM 호출 0회, 토큰 비용 0원, 15ms 이내로 동작하는 `tmux` 자동 창 이름 지휘기**  
로컬 AI 코딩 에이전트(Claude Code, Codex, OpenCode, Gemini CLI, Antigravity `agy`)의 대화 제목과 SSH 호스트, Git/폴더명을 실시간으로 읽어 tmux 탭 이름을 자동으로 정리합니다.

</div>

---

## 왜 `tmux-auto-rename`인가요?

AI 코딩 에이전트, SSH, 셸을 여러 창으로 띄우면 tmux 상태바가 의미 없는 이름으로 가득 차게 됩니다.

```text
# 적용 전 (tmux 기본값)
[0] 1:zsh*  2:node  3:2.1.334  4:ssh  5:python3  6:zsh

# 적용 후 (tmux-auto-rename)
[0] 1:api-server*  2:JWT 인증 수정  3:DB 풀 리팩터링  4:ssh:prod-1  5:OpenCode API  6:~
```

화면(`capture-pane`)을 긁어 매번 LLM API를 호출하는 기존 방식과 달리, `tmux-auto-rename`는 포그라운드 프로세스 트리와 열린 파일 디스크립터(FD)를 추적해 **에이전트가 이미 로컬에 저장해 둔 대화 제목·세션 메타데이터를 읽기 전용으로 직접 추출**합니다. **API 비용 0원**, **초저지연(5~15ms)**으로 동작합니다.

---

## 기존 방식과의 비교

| 방식 | AI 작업 제목 표시 | 추가 LLM 비용 | 지연 시간 | 수동 Rename 보호 | 한글/CJK 폭 계산 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **tmux 기본 내장** (`automatic-rename`) | 불가 (`node`, `zsh`, 버전 문자열) | 없음 | 즉시 | 가능 | 미지원 |
| **폴더/명령어 기반 플러그인** (`tmux-window-name`, `tmux-autoname`) | 프로젝트·브랜치명만 | 없음 | 빠름 | 가능 | 일부 |
| **LLM 폴링 데몬** (`tmux-ai-titles`) | 가능 (`capture-pane` + LLM) | 유료 / 레이트리밋 | 수 초 | 상이 | 미지원 |
| **`tmux-auto-rename`** | **가능 (로컬 메타데이터 직독)** | **0원** | **~5–15 ms** | **완벽 (`@auto_title`)** | **지원 (East Asian Width)** |

---

## 동작 원리

```mermaid
flowchart LR
    H["tmux 훅 및 디바운스 status-right"] --> P["포그라운드 프로세스 및 FD 추적기<br/>(Linux /proc 고속 경로 · macOS ps/lsof)"]
    P --> C["프로바이더 체인<br/>agy -> claude -> codex -> opencode -> gemini -> ssh -> shell -> generic"]
    C --> W["한글/CJK 폭 압축기<br/>불용어 제거 · 스피너 정리 · 포맷 이스케이프"]
    W --> T["단일 배치 tmux 업데이트<br/>@auto_title + automatic-rename"]
```

1. **논블로킹 트리거**: `after-new-window`, `pane-focus-in`, `after-select-window`, `client-session-changed` 훅과 디바운스된 `--status-hook`을 통해 상태바를 멈추지 않고 이름을 최신 상태로 유지합니다.
2. **프로세스 및 FD 역추적**: 각 pane의 포그라운드 프로세스 그룹(`tpgid`)과 하위 프로세스를 확인하고, Linux `/proc/<pid>/fd` (macOS/BSD는 `lsof`)에서 열린 세션 파일을 찾아 정확한 대화 ID를 특정합니다.
3. **읽기 전용 메타데이터 조회**: 로컬 SQLite DB(`?mode=ro`)나 `.jsonl` 끝부분만 안전하게 읽어 추가 토큰 소모 없이 제목을 추출합니다.
4. **한글/CJK 폭 기반 스마트 압축**: tmux 제어 문자(`#`, `[`, `]`)와 AI CLI 스피너(`✳`, `⠐`, `⠋`)를 제거하고, 한글·한자·일본어 2칸 폭을 정확히 계산해 지정 컬럼 폭(`@auto_rename_max_cols`) 안에 깔끔하게 맞춥니다.
5. **수동 이름 완벽 보호**: `tmux rename-window`를 직접 덮어쓰지 않고 `@auto_title` 옵션을 사용하므로, 사용자가 창 이름을 직접 변경하면 tmux 기본 동작대로 `automatic-rename`이 꺼져 수동 이름이 유지됩니다 (`prefix + R`로 언제든 자동 모드 복귀 가능).

---

## 지원 에이전트 및 소스

| 프로바이더 | 감지 방식 | 로컬 메타데이터 소스 (읽기 전용) | 토큰 비용 |
| :--- | :--- | :--- | :---: |
| **Antigravity (`agy`)** | `agy` 프로세스 / 바이너리 | 열린 `/presence/<uuid>.lock` 및 `/conversations/<uuid>.db` FD → `~/.gemini/antigravity-cli/conversation_summaries.db` | 0원 |
| **Claude Code (`claude`)** | `claude`, `node .../claude`, 또는 `/claude/` 경로의 버전 바이너리(예: `2.1.334`) | 열린 `.jsonl` / `session-env` FD → `~/.claude/sessions/<pid>.json` → 프로젝트 `.jsonl` 테일 읽기 (`custom-title` > `ai-title` > `summary`) → 스피너 제거 OSC 제목 | 0원 |
| **OpenAI Codex (`codex`)** | `codex` 프로세스 / 바이너리 | 열린 `rollout-*-<uuid>.jsonl` FD → `~/.codex/session_index.jsonl` → `~/.codex/state_*.sqlite` (`threads.title`) | 0원 |
| **OpenCode (`opencode`)** | `opencode` 프로세스 / 바이너리 | `$OPENCODE_DATA/opencode.db` 또는 `~/.local/share/opencode/opencode.db` (`session_v2` / `session`) | 0원 |
| **Gemini CLI (`gemini`)** | `gemini` 프로세스 / 바이너리 | OSC 창 제목 → 열린 chat JSON FD 또는 `~/.gemini/tmp/*/chats/*.json` | 0원 |
| **OpenSSH (`ssh`)** | `ssh` 인자 파싱 | OpenSSH 옵션 플래그(`-p`, `-i`, `-o`, `--`, `user@host`, `ssh://`) 분석 → `ssh:<host>` | 0원 |
| **셸 (Shells)** | `bash`, `zsh`, `sh`, `fish`, `dash`, `nu`, `pwsh`, `tcsh`, `ksh` | `~` 또는 현재 폴더명; 옵션 활성화 시 Git 루트/브랜치(`@auto_rename_git_root`) | 0원 |
| **기타 프로그램** | 그 외 모든 포그라운드 명령 | 정제된 OSC `pane_title` (`hostname`, `localhost`, `user@host:` 제외) 또는 `명령어:폴더` | 0원 |

---

## 설치 방법

### 요구 사항

- **tmux** 3.2 이상
- **Python** 3.9 이상 (표준 라이브러리만 사용 — 외부 런타임 패키지 없음)
- **OS**: Linux (`/proc`) 또는 macOS / BSD (`ps` + `lsof`)

### 방법 1: TPM (Tmux Plugin Manager) — 권장

`~/.tmux.conf`에 아래 한 줄을 추가한 뒤 `prefix + I`를 누르세요.

```tmux
set -g @plugin 'yazzang-homelab/tmux-auto-rename'
```

### 방법 2: 단독 설치 스크립트 (TPM 없이 설치)

```bash
curl -fsSL https://raw.githubusercontent.com/yazzang-homelab/tmux-auto-rename/main/install.sh | bash -s -- --configure
tmux source-file ~/.tmux.conf
```

또는 저장소를 클론해서 설치할 수도 있습니다:

```bash
git clone https://github.com/yazzang-homelab/tmux-auto-rename.git
cd tmux-auto-rename
./install.sh --configure
tmux source-file ~/.tmux.conf
```

### 방법 3: `pipx` / `uv` / `pip`

```bash
pipx install git+https://github.com/yazzang-homelab/tmux-auto-rename.git
# 또는
uv tool install git+https://github.com/yazzang-homelab/tmux-auto-rename.git
```

설치 확인:

```bash
tmux-auto-rename --doctor
```

---

## 진단 및 드라이 런 (미리보기)

tmux를 실제로 수정하지 않고 모든 창의 이름 결정 결과를 미리 확인할 수 있습니다:

```bash
tmux-auto-rename --dry-run
```

JSON 출력:

```bash
tmux-auto-rename --json
```

환경 및 로컬 에이전트 저장소 진단:

```bash
tmux-auto-rename --doctor
```

---

## 설정 옵션

`~/.tmux.conf`에서 TPM 로드(`run '~/.tmux/plugins/tpm/tpm'`) 또는 `run-shell` **위쪽**에 원하는 옵션을 추가하세요.

| tmux 옵션 | 기본값 | 설명 |
| :--- | :--- | :--- |
| `@auto_rename_max_cols` | `18` | 창 제목 최대 표시 너비 (최소 `6`, 한글·한자 등은 2칸으로 계산). |
| `@auto_rename_interval` | `3.0` | 상태바 백그라운드 갱신(`--status-hook`) 최소 간격(초). |
| `@auto_rename_status_refresh` | `on` | `off`로 설정 시 `status-right`를 수정하지 않고 tmux 이벤트 훅으로만 갱신. |
| `@auto_rename_reset_key` | `R` | 수동으로 이름 바꾼 창에서 자동 이름 모드를 다시 켜는 단축키 (`prefix + <key>`, `off`로 비활성화). |
| `@auto_rename_git_root` | `off` | `on` 설정 시 셸 창이 하위 폴더 대신 Git 저장소 루트 이름을 표시. |
| `@auto_rename_git_branch` | `off` | `@auto_rename_git_root`와 함께 `on` 설정 시 `main`/`master` 외 브랜치를 `저장소:브랜치`로 표시. |
| `@auto_rename_sessions` | `off` | 선택 기능: 순수 숫자로 된 세션명(`0`, `1` 등)을 작업 폴더/Git 루트 이름으로 자동 변경. |
| `@auto_rename_cwd_fallback` | `on` | FD 일치가 없을 때 현재 작업 폴더(CWD) 기준 최신 세션 조회 허용 여부. |
| `@auto_rename_providers` | `agy,claude,codex,opencode,gemini,ssh,shell,generic` | 활성 프로바이더 우선순위 목록(쉼표 구분). |
| `@auto_rename_agy_db` | `~/.gemini/antigravity-cli/conversation_summaries.db` | Antigravity SQLite DB 사용자 지정 경로. |
| `@auto_rename_claude_dir` | `~/.claude` | Claude Code 상태 디렉터리 경로. |
| `@auto_rename_codex_dir` | `~/.codex` | Codex CLI 상태 디렉터리 경로. |
| `@auto_rename_opencode_db` | `~/.local/share/opencode/opencode.db` | OpenCode SQLite DB 경로 (`$OPENCODE_DATA`, `$XDG_DATA_HOME` 지원). |
| `@auto_rename_gemini_dir` | `~/.gemini` | Gemini CLI 상태 디렉터리 경로. |

설정 예시 (`~/.tmux.conf`):

```tmux
set -g @auto_rename_max_cols 20
set -g @auto_rename_git_root on
set -g @auto_rename_git_branch on
set -g @auto_rename_sessions on

set -g @plugin 'yazzang-homelab/tmux-auto-rename'
```

---

## 수동 이름 변경 보호 및 복구

`tmux-auto-rename`은 `rename-window`를 강제로 호출하지 않고 `@auto_title` 변수를 통해 이름을 표시합니다.

- `prefix + ,` 등으로 창 이름을 직접 바꾸면 tmux가 해당 창의 `automatic-rename`을 `off`로 전환하며, `tmux-auto-rename`은 수동 이름을 절대 덮어쓰지 않습니다.
- 다시 자동 제목으로 돌리고 싶을 때는 **`prefix + R`**을 누르면 즉시 복구됩니다.

---

## 커스텀 프로바이더 작성 및 기여

새로운 CLI 에이전트나 도구 프로바이더 추가 방법은 [CONTRIBUTING.md](CONTRIBUTING.md)를 참고해 주세요.

---

## 개인정보 및 보안 원칙

- **외부 네트워크 통신 0건**: 어떤 외부 API나 모델 서버도 호출하지 않습니다.
- **읽기 전용 DB 접근**: 모든 SQLite DB는 `?mode=ro` URI 모드와 짧은 타임아웃(`0.2s`)으로만 열어 실행 중인 에이전트에 간섭하지 않습니다.
- **로컬 전용 동작**: 모든 제목 정보는 로컬 `tmux` 서버 내부에서만 유지됩니다.

---

## 라이선스

[MIT](LICENSE) © 2026 Lee SaYah

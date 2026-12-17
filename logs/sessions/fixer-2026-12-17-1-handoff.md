---
type: "handoff"
project: "fixer"
date: "2026-12-17"
session: 1
summary: "CI 실패 병목: 고치는 작업 15분 뒤 생성, 실패 로그 첨부, 3번 넘으면 루시 알림"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-17-1-case]]"
prev: "[[fixer-2026-12-16-1-handoff]]"
next: ""
gbrain: "전송됨"
---

# 2026-12-17 — CI 실패 병목: 고치는 작업 15분 뒤 생성, 실패 로그 첨부, 3번 넘으면 루시 알림

## 한 일
- parts PR #70 CI 실패 원인 확인: command-palette part 높이 200px가 미리보기 뷰포트 180px를 넘어 `tests/test_site.py:86` 실패. 12:32 커밋(172px)으로 CI 녹색.
- FIXER 병목 수정(PR #230, squash 머지 a561c30):
  - 막는 빨간 PR의 고치는 작업 생성 2시간 → 15분(`CI_FIX_AFTER_HOURS = 0.25`)
  - `github.failed_log()`: 실패 job 로그에서 실패 줄만 뽑아 고치는 작업 프롬프트에 첨부
  - PR당 고치는 작업 3번(`MAX_CI_FIX_TASKS`) 넘으면 루시에게 `ci_stuck` 알림
  - 텔레그램 정체 알림 3 → 1시간, 충돌 알림은 `CONFLICT_WAKE_AFTER_HOURS = 2`로 분리
  - 테스트 4개 추가, 전체 984 passed, CI 녹색
- main과 충돌(README_CLAUDE.md, tests/test_automerge.py, 양쪽 추가만) 병합 후 머지.

## 결정과 이유
- 충돌 알림 시간은 그대로 둠: 기존 테스트가 "충돌은 먼저 고치는 작업만, 루시는 나중"을 전제.
- 로그를 FIXER가 직접 읽어 붙임: 러너 세션은 `gh`가 막혀 로그를 못 읽고 추정으로 고쳤음(#66, #24 사례).
- 주인 지시: 앞으로 PR은 CI 통과하면 묻지 않고 자동 머지.

## 막힌 점
- `failed_log()`의 실제 GitHub 로그 다운로드(302 리다이렉트)는 실환경 미확인.

## 다음에 할 일
- NAS 업데이트 후 다음 빨간 PR에서 고치는 작업 프롬프트에 "Failing CI log" 구역이 붙는지 확인.
- 러너 세션이 브라우저 테스트를 못 돌려(Chromium 안 뜸) parts 작업을 CI 확인 없이 done 처리하는 문제는 남아 있음.

## 주인이 할 일
- [ ] NAS fixer가 a561c30 이후 버전으로 업데이트됐는지 확인

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-17-1-case]]
- 이전: [[fixer-2026-12-16-1-handoff]]
- 다음:

---
type: "handoff"
project: "fixer"
date: "2026-12-13"
session: 1
summary: "열린 PR 방치 원인(충돌 PR이 머지 대기로 표시) 해결: #165 닫기, #168 충돌 표시·루시 알림·대체 PR 자동 닫기"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-13-1-case]]"
prev: "[[fixer-2026-12-12-1-handoff]]"
next: "[[fixer-2026-12-15-1-handoff]]"
gbrain: "전송됨"
---

# 2026-12-13 — 열린 PR 방치 원인(충돌 PR이 머지 대기로 표시) 해결: #165 닫기, #168 충돌 표시·루시 알림·대체 PR 자동 닫기

## 한 일
- 원인 조사: 개인 작업이 "같은 저장소 PR #165 열려 있음, CI 통과·머지 대기"로 11시간 멈춤. 실제로는 #165가 main과 충돌(dirty)이었고, 같은 변경은 #167로 이미 main에 머지돼 있었음. FIXER는 검토 단계에서 머지/닫힘만 확인해 오래된 `ci_result=green`을 계속 보여 주며 저장소를 막고 있었음.
- #165를 "#167로 대체됨" 코멘트와 함께 닫음(주인 승인).
- PR #168 머지(squash `bcdf385`): `automerge._refresh_pr_state`가 충돌이면 `ci_result=conflict`("충돌, 해결 필요"), 충돌 PR이 2시간 넘게 막으면 루시에게 `conflict` 이벤트 1번(`<job>+conflict`), `fix_pr` 작업의 PR이 부모 브랜치가 아닌 곳에 머지되면 부모 PR 자동 닫기(`github.close_pr`, `get_pr.base_ref`), 막힘 텔레그램 24시간에서 3시간으로.
- #168이 #169(미우 질문함)와 README_CLAUDE.md 상태 줄에서 충돌 → main 머지로 두 줄 모두 유지.
- 테스트: 새 테스트 5개(4개는 옛 코드에서 실패 확인), 전체 pytest 765 통과, PR CI(pytest·docker-build) 초록.

## 결정과 이유
- 대체 PR 판별은 새 필드 대신 기존 `fix_pr` + 수정 PR의 base 브랜치(부모 head 브랜치가 아니면 대체)로 함. DB 열 추가 없이 최소 변경.
- 충돌 알림은 `wake()` 대신 `lucy_webhook.notify` 직접 호출: `wake()`는 `stage_since`를 새로 써서 막힘 시간 계산이 초기화되기 때문.

## 막힌 점
- FIXER DB를 볼 수 없어 #167 작업에 `fix_pr`가 있었는지 미확인.
- 실제 GitHub 닫기·루시 웹훅 연동은 미확인(테스트는 가짜 GitHub).

## 다음에 할 일
- 작업마다 README_CLAUDE.md 맨 위에 상태 줄을 넣는 방식은 같은 날 PR끼리 거의 매번 충돌함. 세션 파일로 나누는 방안 검토(주인 결정 전).

## 주인이 할 일
- [ ] NAS에서 FIXER 업데이트(`bot-update-fixer`) 손으로 실행: #168은 깃허브에서 직접 머지해 자동 배포가 안 돎
- [ ] 업데이트 뒤 저장소 대기 화면에서 충돌 PR 표시("충돌, 해결 필요") 확인
- [ ] 루시 규칙에 "다시 적용 작업은 fix_pr에 원래 PR" 넣을지 결정

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-13-1-case]]
- 이전: [[fixer-2026-12-12-1-handoff]]
- 다음: [[fixer-2026-12-15-1-handoff]]

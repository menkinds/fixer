---
type: "handoff"
project: "fixer"
date: "2026-12-08"
session: 1
summary: "질문 3단계(루시→용용 자동 이관)·병합 버튼·nas-runner 연동 시간대 수정·여러 저장소 PR 정리"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-08-1-case]]"
prev: "[[fixer-2026-12-07-1-handoff]]"
next: "[[fixer-2026-12-08-2-handoff]]"
gbrain: "전송됨"
---

# 2026-12-08 — 질문 3단계(루시→용용 자동 이관)·병합 버튼·nas-runner 연동 시간대 수정·여러 저장소 PR 정리

## 한 일
- FIXER #80: 러너 컨테이너가 재시작돼 중단된 작업("컨테이너가 다시 시작되어 중단됨")은 횟수를 세지 않고 바로 다시 시도(NAS 01:30–06:00 꺼짐 대비).
- FIXER #81: 훅 400 원인 — 프롬프트가 claude-runner MAX_PROMPT(2만 자)를 넘음. 보내기 전 2만 자로 자르고, 4xx면 화면에 "이유: …" 표시.
- FIXER #82: 자동 병합이 규칙에 걸린 작업 화면에 "확인하고 병합" 버튼.
- FIXER #84: needs_review 작업이 질문을 만들지 않아 3단계(에르메스→루시→용용)가 안 돌던 문제. 작업당 질문 하나 생성, 루시가 FIXER_LUCY_TIMEOUT_MIN(기본 120분) 안에 답 안 하면 용용에게 자동 이관. 여러 저장소 작업도 버튼으로 함께 병합.
- fixer #83 검토·수정: nas-runner finished_at(KST, 시간대 없음)을 UTC 컨테이너가 잘못 읽는 버그 → FIXER_NAS_RUNNER_UTC_OFFSET(기본 +09:00). PR이 지운 README_CLAUDE 기록 복구. main 병합, 466 통과, 머지.
- nas-runner #111: main 병합·README_CLAUDE 충돌 해결, CI 통과, 머지. studios #371, pantry #74, nas-runner #110 머지.
- parts #16(기본 CI): 실패 두 건은 테스트 버그 — 즐겨찾기 필터 뒤 숨은 첫 카드를 기다림, CSP(unsafe-eval 없음)에서 문자열 wait_for_function. 둘 다 고쳐 CI 통과, 머지.
- 오래된 PR 점검: pantry #68·cBossard #109는 이미 다른 PR이 대신함. gbrain-nas #237은 main 기준으로 새로 #245(설명 없던 키 26개) 만들어 머지.
- Hermes: config.yaml 단일 파일 마운트가 원자적 rename을 막아(EBUSY) 재시작 반복 → data/ 안으로 옮기고 마운트 제거한 compose를 주인에게 전달.

## 결정과 이유
- needs_review 질문은 작업·잡마다 하나(claim_webhook으로 중복 방지). 병합되거나 닫히면 질문도 닫음.
- 시간대는 설정값으로(기본 +09:00). NAS 로그가 시간대를 안 남기기 때문.
- 오래된 충돌 PR은 리베이스보다 새로 만들기 — 기록 파일까지 건드려 충돌이 큼.

## 막힌 점
- 자동 모드 권한 검사가 PR 닫기(PATCH state=closed)를 막음 → 주인이 직접 닫기.
- 로컬에서 parts 브라우저 테스트 불가(pip이 playwright 버전을 바꿈) → CI로 확인.

## 다음에 할 일
- 저장소 deploy/hermes compose를 data/config.yaml 방식으로 맞추고 .env.example에 API_SERVER_KEY(optional) 추가(제안만, 미승인).
- 배포 뒤 질문 3단계와 nas-runner 연동 실제 동작 확인.

## 주인이 할 일
- [ ] NAS 업데이트: gbrain-nas 러너 → nas-runner(NAS_RUNNER_FIXER_TOKEN, 다시 빌드) → FIXER(FIXER_NAS_RUNNER_URL·TOKEN) → Hermes 확인
- [ ] PR 닫기: pantry #68, cBossard #109, gbrain-nas #237
- [ ] 배포 뒤 nas-runner 연동 작업 하나 끝까지 도는지 확인

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-08-1-case]]
- 이전: [[fixer-2026-12-07-1-handoff]]
- 다음: [[fixer-2026-12-08-2-handoff]]

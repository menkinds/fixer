---
type: "handoff"
project: "fixer"
date: "2026-12-12"
session: 1
summary: "FIXER 멈춤 방지(#149·#150·#151)와 관리자 탭 MCP 키 발급(#154), 열린 PR 정리"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-12-1-case]]"
prev: "[[fixer-2026-12-09-3-handoff]]"
next: "[[fixer-2026-12-13-1-handoff]]"
gbrain: "전송됨"
---

# 2026-12-12 — FIXER 멈춤 방지(#149·#150·#151)와 관리자 탭 MCP 키 발급(#154), 열린 PR 정리

## 한 일
- fixer #133 홈 폰 레이아웃(앱 칩 크기·간격), #134 에이전트 개인·회사 목록을 GBrain group으로(gbrain-nas #253과 짝), #140 병합 충돌 해결 — 모두 머지.
- 열린 PR 정리: studios #386 CI 빨강(header.js `pickers.hidden=false`) 고쳐 머지 → 스튜디오 작업 막힘 풀림. meeting-minutes #6 닫음(버그 아님), #15 1단계(여러 줄 선택·화자 지정) #21 머지 후 닫음, 후속 지시서 `/home/user/meeting-minutes-15-followup-spec.md`.
- fixer #149: 한 번 보냈다가 실패해 돌아온 작업(job_id 있음)이 `waiting_repo`가 되면 `is_eligible`에서 빠져 영영 다시 확인 안 되던 교착 수정.
- fixer #150: 확인 대기 PR이 같은 저장소 작업을 막을 때 ① CI 빨강 2시간 넘으면 같은 브랜치 고치는 `[CI 수정]` 작업 1회(fix_pr, 원래 PR 닫히면 안 보냄) ② 24시간 넘으면 텔레그램(작업당 하루 1번) ③ PR 상태 못 읽음을 파이프라인 메모·이벤트·대기 사유에 표시.
- fixer #151: 대기 메모는 한 번만 쓰여 앞 작업이 끝나도 "아직 열려 있어"가 남음 → 막는 작업이 없으면 실패 횟수·쉬는 중·보낼 수 없음·칸 자리 없음·곧 보냄 중 이유를 보여 줌.
- fixer #154: 헤더 관리자 탭(/agents, 소유자만)에서 MCP 키 발급(`fxo_`, 해시만 저장, 한 번만 보임, no-store, 역할·lane·읽기/쓰기·기간). /mcp가 `Authorization: 키`·`X-Api-Key: 키`도 받음. 폰 헤더 아이콘 간격·마지막 툴팁 가로 넘침 고침, 연결 표는 폰에서 카드.
- 검증: 전체 pytest 711 통과, 각 PR CI(pytest·docker-build) 초록, 관리자 화면 Playwright 360·390px.

## 결정과 이유
- 고정 키는 기존 oauth_tokens 표에 client_id `owner-issued`로 넣음: 역할·lane·scope 검사와 해지를 OAuth 토큰과 그대로 공유.
- 읽기 전용 scope는 tools/list가 아니라 호출 때 막힘(기존 동작 유지).
- Meta 커넥터는 데이터를 Meta AI 개선에 쓴다고 표시 → 처음엔 짧은 기간 권장. 주인은 muse 역할로 연결.

## 막힌 점
- 손으로 머지한 PR은 배포가 안 돌아 #149가 NAS에 늦게 반영됨(주인이 bot-update-fixer 실행).
- NAS DB를 직접 볼 수 없어 멈춘 작업 원인은 코드·화면(먼저 할 작업 줄 없음)으로 추정.

## 다음에 할 일
- 손 머지 뒤 자동 배포(main sha 변경 감지) 넣을지 결정.
- 배포 뒤 멈췄던 "픽서 에이전트 카드 정리·속도" 작업이 나갔는지 확인.

## 주인이 할 일
- [ ] 배포 뒤 "픽서 에이전트 카드 정리·속도" 작업이 나갔는지 확인(안 나갔으면 작업 화면 이유 문구 전달)
- [ ] 손으로 머지한 PR도 자동 배포할지 결정

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-12-1-case]]
- 이전: [[fixer-2026-12-09-3-handoff]]
- 다음: [[fixer-2026-12-13-1-handoff]]

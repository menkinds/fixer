---
type: "handoff"
project: "fixer"
date: "2026-12-08"
session: 2
summary: "초안 PR도 확인하고 병합, 메인 흐름도를 에르메스·질문 3단계 구성으로"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-08-2-case]]"
prev: "[[fixer-2026-12-08-1-handoff]]"
next: "[[fixer-2026-12-08-3-handoff]]"
gbrain: "전송됨"
---

# 2026-12-08 — 초안 PR도 확인하고 병합, 메인 흐름도를 에르메스·질문 3단계 구성으로

## 한 일
- studios #372(프로젝트·보드 사진 추가) 작업이 "실패": 45분 시간 초과로 끝났고 러너가 초안 PR을 남김(CI 통과). "확인하고 병합"이 GitHub HTTP 405 — 초안 PR이라 GitHub가 병합 거절. 초안을 풀고 직접 머지.
- FIXER #88: `github.get_pr`에 draft·node_id, `github.mark_ready`(GraphQL markPullRequestReadyForReview). `approve_merge`는 검사 통과 뒤 초안을 일반 PR로 바꾸고 병합(실패하면 병합 안 함). 자동 경로는 `draft_pr` 규칙으로 멈추고 질문함으로. 새 테스트 3개, 전체 470 통과, 머지.
- FIXER #89: 메인 흐름도를 지금 구성으로. FIXER 칸에 에르메스 노드(/hermes 링크, 에르메스가 든 열린 질문 수 배지·빛남, flow.json `hermes_questions`). 칩: 질문 → 에르메스 → 루시 → 용용. 루시 '대장 · 질문 2차'. 저장소 단계 되돌림 선 '루시 검토' → '멈추면 질문'(에르메스로). 에이전트로 가는 선은 타치코마에서. 휴대폰 폭 캡처로 겹침 확인, 전체 472 통과, 머지.
- 오래된 PR 점검 마무리: gbrain-nas #245 머지, parts #16 머지(테스트 버그 2건 수정).
- Hermes 상태 화면: 동작 중(0.23.6), 재시작 반복 해결 확인. "키를 거부했습니다"(401)는 Hermes에 API_SERVER_KEY가 없거나 값이 다름.
- GitHub 토큰 권한 확인: Pull requests·Contents 쓰기, Actions 읽기, 전체 저장소 — 충분. 405는 권한이 아니라 초안 때문이었음.

## 결정과 이유
- 초안 PR은 주인 승인 때만 일반 PR로 바꿈. 시간 초과 작업은 덜 끝났을 수 있어 자동 병합하지 않음.
- 흐름도의 에르메스는 에이전트 카드가 아니라 /hermes 링크(상태 화면이 이미 있음).

## 막힌 점
- 참고 이미지: 러너가 첨부 서명 URL로 받으면 HTML(로그인 302)이 옴 — 두 작업에서 반복. 원인 추정(Cloudflare Access), 미확인.
- 자동 모드 권한 검사가 PR 닫기와 원격 브랜치 덮어쓰기를 막음.

## 다음에 할 일
- 첨부 이미지 302 원인 확인과 수정(Access 우회 경로 또는 러너 내부 주소).
- studios #372 화면에서 버튼·붙여넣기·끌어다 놓기 실제 동작 확인 결과 받기. 중복 판정(지각 해시) 별도 작업 여부.

## 주인이 할 일
- [ ] NAS 업데이트: gbrain-nas 러너 → nas-runner(토큰, 다시 빌드) → FIXER(URL·토큰) → Hermes 확인, studios도 업데이트
- [ ] Hermes `data/.env`에 API_SERVER_KEY를 넣고 FIXER_HERMES_API_KEY와 같게 맞춘 뒤 둘 다 재시작
- [ ] studios 사진 추가(버튼·붙여넣기·끌어다 놓기) 직접 눌러 보기
- [ ] PR 닫기: pantry #68, cBossard #109, gbrain-nas #237
- [ ] FIXER 작업 "스튜디오스 프로젝트 보드 사진추가" 완료 처리

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-08-2-case]]
- 이전: [[fixer-2026-12-08-1-handoff]]
- 다음: [[fixer-2026-12-08-3-handoff]]

# 2026-12-11 루시 웹훅: 사건당 한 번만 깨우기

## 한 일
- "PR 병합 확인 필요" 질문(automerge `_ask_review`)을 없앰. PR의 신호는 job_ended 웹훅 하나.
- 깨우는 사건을 `lucy_webhook.WAKE_KINDS`/`wakes_lucy()` 한 곳에 모음. 재시도 예약된 실패·재시도·보냄은 문서함 기록만.
- 모든 웹훅에 `event_id`. `lucy_events` 표(schema.sql, IF NOT EXISTS)에 먼저 저장 → 같은 id는 두 번 안 보냄.
- MCP `claim_event`(루시 토큰만): 첫 호출 성공, 둘째는 409 "already claimed by X at T".
- 안 맡은 사건은 `FIXER_LUCY_RESEND_MIN`(기본 30분)마다 같은 event_id로 최대 2번 다시 보냄(scheduler tick의 `resend_pass`).
- PR이 병합·닫히면 그 PR에 달린 열린 질문을 "PR merged/closed"로 닫음(`db.close_pr_questions`, 웹훅 없음). 스케줄러 틱마다 `close_landed_pr_questions`도 돎.

## 정한 것(물어볼 수 없어서)
- Lara `## 질문`으로 끝난 작업은 예전처럼 job_ended(questions) + question_asked를 둘 다 보냄(목록에 둘 다 있고 기존 테스트가 그렇게 기대). 한 번으로 줄일지는 주인이 정할 것.
- 같은 작업(job)당 job_ended는 한 번(기존 규칙 유지, event_id에 사건 종류 포함).
- Hermes로 가는 question_asked(`_post_hermes`)는 루시 웹훅이 아니라 그대로 둠.

## 확인
- pytest 전체 통과(새 tests/test_lucy_wake.py 포함).

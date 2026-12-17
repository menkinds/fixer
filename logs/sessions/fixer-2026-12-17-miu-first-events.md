# 2026-12-17 미우 우선 이벤트 처리 (FIXER_MIU_FIRST_EVENTS)

용용 결정: 미우(muse)가 루시의 개인 레인 웹훅 이벤트를 먼저 받아 루시 사용량을 아낀다. 기본 꺼짐.

- 스위치: `FIXER_MIU_FIRST_EVENTS=1`(선택 키, .env.example·OPTIONAL_KEYS). 꺼짐이거나 `muse_set_up()`이 거짓이면 전과 같다.
- `lucy_webhook._send_new`: 개인 레인(레인 모르면 작업이 개인일 때만)이면 `first_to='muse'`로 저장 후 Muse 웹훅(2회 시도, `first: muse`)으로 보냄.
  웹훅이 없으면 폴링만, 웹훅 실패면 문서함 기록(tachikoma) 후 즉시 루시에게. 이미 뮤즈 단계를 지난 질문(`to_lucy`)은 `direct=True`로 루시에게 바로.
- db.py: lucy_events 열 5개 ALTER 이관, `claim_lucy_event(…, role)`, `escalate_lucy_event`, `muse_stage_timed_out`, `pending_lucy_events`. 재전송 쿼리는 미우 단계 제외·미우가 맡았다가 넘긴 이벤트 포함.
- mcp.py: `escalate_event_to_lucy`(muse만, note 필수, 두 번째는 409), `list_pending_events`(muse=미우 단계, 루시=전부, 그 외 403), claim_event는 미우 단계에서 Hermes 403·넘긴 뒤 미우 409·루시는 미우가 맡은 뒤에도 재claim 가능.
- 폴백: `lucy_webhook.miu_timeout_pass`를 스케줄러 tick과 60초 루프에서 `muse_fallback_pass` 옆에 호출(`MUSE_ANSWER_TIMEOUT_MIN`).
- 테스트 tests/test_miu_first_events.py 15개. 관련 파일 368개 통과(전체 한 번에는 시간 제한으로 못 돌림; 아래 목록은 돌린 범위). README "Lucy webhook events"에 설명 추가.
- 돌린 범위: test_miu_first_events, lucy_wake, muse_*, agents, ask_lucy, owner_answers_lucy, hermes, flow, readme_links, mcp*, automerge, events_migration, fixer, scheduler, questions, owner_tasks, spec_prompt.

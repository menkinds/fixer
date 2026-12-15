# 2026-12-12 질문 체인 Hermes → Muse → Lucy (코드)

PR #148은 문서만 main에 들어가 코드가 없었다. 이번에 실제 코드를 넣음.

- db.py: `questions.muse_sent_at` 자동 추가, `hand_to_muse`(조건부 UPDATE, 한 명만 이김), `hand_to_lucy`가 출발 단계(hermes/muse)를 받음, `muse_timed_out`, 질문함 단계 필터(`level`).
- question_route.py: `muse_set_up()`(FIXER_PENDING_KEYS·FIXER_PENDING_PUBLIC_AGENTS에 muse 또는 FIXER_MUSE_WEBHOOK_URL), `escalate_to_muse`, 뮤즈 웹훅(2번 시도, 실패하면 루시), `muse_fallback_pass`(MUSE_ANSWER_TIMEOUT_MIN, 기본 30), Hermes 10분 시간 초과·무료 LLM 넘김은 뮤즈가 준비됐으면 뮤즈 단계로, 아니면 예전처럼 루시로. 루시 웹훅은 `question_asked:<id>` event_id로 질문당 1번.
- mcp.py·agents.py: 새 도구 `escalate_to_muse`(Hermes), `escalate_to_lucy`는 Muse도 가능. 새 에스컬레이션은 note(이유) 필수, Hermes의 escalate_to_lucy는 예전 호환으로 note 선택. 문서함 1줄(actor hermes/muse/tachikoma).
- scheduler.py: tick과 60초 보조 루프에서 `muse_fallback_pass`.
- 질문함: 루시 탭은 루시 단계만, `?level=hermes|muse|all` 필터 칩, 카드에 단계 배지. 용용 탭은 그대로.
- config.py·.env.example: FIXER_MUSE_WEBHOOK_URL, FIXER_MUSE_WEBHOOK_SECRET(비밀), MUSE_ANSWER_TIMEOUT_MIN.
- 테스트: tests/test_muse_chain.py 15개 + test_agents 수정.

## 판단한 것
- 뮤즈가 준비 안 됐을 때 Hermes의 escalate_to_muse는 오류 대신 바로 루시로 보냄.
- 새 질문이 처음부터 뮤즈로 가지는 않음(Hermes 또는 무료 LLM 단계를 거친 뒤에만).
- 전체 pytest는 이 환경에서 너무 느려(약 50개/110초) 관련 파일 묶음만 돌림.

- 2026-12-12 (질문 체인 코드 진짜로 추가): `escalate_to_muse`(Hermes)·`escalate_to_lucy`(Hermes·Muse), `questions.route_to='muse'`+`muse_sent_at`, Hermes 10분 시간 초과·무료 LLM 넘김은 뮤즈가 준비됐으면 뮤즈 단계 먼저(아니면 바로 루시), 뮤즈 웹훅(선택)·`MUSE_ANSWER_TIMEOUT_MIN`(기본 30) 시간 초과·웹훅 실패 시 루시, 루시 웹훅은 질문당 1번. 질문함 루시 탭은 루시 단계만(+`?level=` 필터). 새 `tests/test_muse_chain.py` 15개 포함 관련 파일 통과, 전체 pytest는 느려서 못 돌림. (logs/sessions/2026-12-12-muse-chain-code.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`: 뮤즈를 웹훅으로 깨울 때만 `FIXER_MUSE_WEBHOOK_URL`·`FIXER_MUSE_WEBHOOK_SECRET`, 필요하면 `MUSE_ANSWER_TIMEOUT_MIN`(모두 선택) ② FIXER 컨테이너 다시 만들기(DB 열 자동 추가) ③ Hermes `data/config.yaml` MCP include에 `escalate_to_muse` 추가(`deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ④ 뮤즈 MCP는 OAuth로 이미 연결돼 있어야 함.

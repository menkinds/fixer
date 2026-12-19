# 2026-12-19 Pickle Kiwi 에이전트 추가

- 요청: Kiwi(Pickle 앱 GBrain 위키 도우미)와 Lucy가 FIXER로 질문·답을 주고받게 함. 소유자 승인 2026-12-19.
- 한 일: agents.py에 kiwi 역할(도구 4개, MCP 전용, 개인 레인, .env 토큰 없음). mcp.py에서 kiwi는 list_questions(to=kiwi만)·answer_question(close만, route_to='kiwi'만)·ask_lucy(Lucy로 바로)·report_event(question_answered/other)만. 루시 전용 ask_kiwi 추가(route_to='kiwi', 웹훅·텔레그램 없음). Kiwi가 닫으면 question_asked 웹훅 1회(direct, event_id question_answered:kiwi:<id>, answered_by kiwi). /agent-pending LEVELS에 kiwi, .env.example 기본 muse,kiwi. 질문함 "키위" 탭.
- 막은 것: db.list_questions는 kiwi 질문 제외, 에르메스·뮤즈는 kiwi 질문 답 불가, kiwi 질문 escalate 불가. 루시 시간 초과 폴백은 원래 NULL/'lucy'만 봄.
- 시험: tests/test_kiwi.py 10개.
- 사람이 할 일: NAS .env에 FIXER_PENDING_PUBLIC_AGENTS=muse,kiwi, FIXER 갱신, /agents에서 kiwi 키 발급.
- 메모: 발급 키로 /api/를 부르면 403이 아니라 401(OAuth류 토큰은 /api에서 원래 거부).

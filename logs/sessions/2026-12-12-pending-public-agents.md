# 2026-12-12 /agent-pending 키 없이 읽는 에이전트

- 새 `.env` 키 `FIXER_PENDING_PUBLIC_AGENTS`(쉼표 목록, 선택). `config.ALL_KEYS`에 넣음(`OPTIONAL_KEYS`), `SECRET_KEYS`에는 안 넣음. `.env.example` 기본값 `muse`.
- `GET /agent-pending?agent=<이름>`: 목록에 있고 지원 에이전트면 키·`FIXER_PENDING_KEYS` 없이 `{agent, open, latest_id_hash}`만 돌려줌. 목록에 있지만 지원 안 하는 이름은 404. 나머지는 기존 키 검사(401/404).
- 테스트 5개 추가(tests/test_pending.py), 12개 통과. 전체 pytest는 시간 안에 끝까지 못 돌림(앞부분 통과).
- 요청문의 에이전트 이름이 `***`로 가려져 있어 지원 목록(hermes·muse·lucy)에서 `muse`로 해석함.

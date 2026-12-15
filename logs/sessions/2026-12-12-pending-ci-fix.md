# 2026-12-12 PR #158 CI 수정
- test_env_example_descriptions: `FIXER_PENDING_KEYS`가 `config.SECRET_KEYS`에 없었음 → 추가(키 값이라 비밀 목록). `.env.example`은 그대로.
- test_only_three_fields_and_hash_changes: 질문 id가 무작위라 `id DESC`는 시간 순서가 아님 → `ORDER BY created_at DESC, rowid DESC`.
- 확인: `pytest tests/test_pending.py tests/test_fixer.py -q` 23 passed. 전체 pytest는 120초 안에 안 끝나 완주 못 함(앞부분 점은 모두 통과).

- 2026-12-12 (PR #158 CI 수정): `FIXER_PENDING_KEYS`를 `config.SECRET_KEYS`에 등록, `pending.py` 최신 질문 정렬에 `rowid DESC` 추가. pending·fixer 테스트 23개 통과, 전체 pytest 완주 못 함. (logs/sessions/2026-12-12-pending-ci-fix.md)

# 2026-12-17 미우 공유 역할: 권한 제한·actor miu·운영 규칙

- mcp.py: role muse는 `call_tool`에서 actor를 `miu`로 고정. create_task는 owner_only·priority top 403, update_task priority top 403, report_event는 `MUSE_EVENT_KINDS`(9종). ask_owner·withdraw_owner_question은 그대로 403.
- 운영 규칙: kv `ops_rules`(JSON text/updated_by + kv.updated_at), `get_ops_rules`(muse·hermes·루시급), `set_ops_rules`(루시만, 20000자, 문서함 1건), 기본문 `ops_rules_default.md`. /hermes에 읽기 전용 카드.
- 선택: 미우가 ask_lucy로 올린 질문의 agent는 기존대로 `muse`(질문함 칩 때문). 문서함 작성자 필터는 events 테이블 값을 그대로 쓰므로 miu·lucy가 따로 나온다.
- 기본문에서 저장소만으로 불분명한 줄은 요청문 그대로 적음(C/B앱 구분, Lara shutdown: off).
- 테스트: tests/test_muse_limits.py, test_agents.py의 miu 기대값 수정.

# 2026-12-11 사용량 추이: 루시 선을 문서함 기록에서 만들기

- `report_event`(루시)가 저장한 메모에 "주간 사용량 n%"(소수 허용, 0~100)가 있으면 `agent_usage`에 루시 표본 1개 저장. recorded_at = 사건 시각. 표 `agent_usage`에 `event_id` 칸 + 부분 유일 색인으로 사건당 한 번만(`INSERT OR IGNORE`).
- 시작 때 `db.init_db()`가 `events.backfill_usage()`로 기존 루시 사건을 한 번 훑음(여러 번 돌려도 같음).
- `report_usage`는 그대로. 같은 시각 표본이 둘 다 있어도 둘 다 남김.
- 범례 "자기 보고" → "문서함 기록"(templates/usage.html).
- 허용한 것: 행위자가 lucy인 사건만(Hermes 사건은 무시). 한 메모에 여러 번 나오면 마지막 값.
- 테스트: tests/test_usage_from_events.py (파싱·중복 없음·backfill), test_usage·test_mcp_dispatch 통과. 전체 pytest 미확인.

- 2026-12-11 (루시 사용량 선을 문서함에서): report_event 메모의 "주간 사용량 n%"를 루시 표본으로 저장(event_id로 중복 방지), 시작 때 backfill, 범례 "문서함 기록". 새 테스트 통과, 전체 pytest·브라우저 미확인. (logs/sessions/2026-12-11-usage-from-events.md)

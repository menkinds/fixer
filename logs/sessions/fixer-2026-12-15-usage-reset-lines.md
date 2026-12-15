# 2026-12-15 사용량 추이 리셋 시각·리셋 선

- 루시 카드: `agent_usage.reset_at`(새 열)의 최신 값. report_usage의 `reset_at`(ISO/유닉스) 또는 plan_note·문서함 note의 "리셋 MM/DD HH:MM"(KST)에서 저장. 없으면 "—".
- 리셋 선: 저장된 시각만 사용(라라 `usage_samples.five_reset/seven_reset`, 루시 `agent_usage.reset_at`). 10분 안 값은 한 선으로 합침. 라라 5시간은 1일 보기만. 저장 시각이 없으면 선 없음. "50%p 넘게 내림" 규칙 삭제.
- 라라 주간 출처: runner quota `seven_day.resets_at`(유닉스 초)을 `usage.parse`가 그대로 저장. 출처는 맞음(밀리초 값은 1000으로 나눔).
- 테스트: tests/test_usage.py 새 7개, usage·mobile 32개 + events_filters·mcp_dispatch 31개 통과. 전체 pytest·브라우저 미확인.

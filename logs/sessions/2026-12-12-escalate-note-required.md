# 2026-12-12 escalate_to_lucy note 필수 (Hermes 포함)

- `mcp._escalate`: 모든 호출자(Hermes·Muse)의 `note`가 없거나 공백뿐이면 400 "note is required", 질문은 그대로(DB·웹훅 안 건드림). 도구 스키마 `required`에 note 추가.
- 자동 올림(뮤즈 시간 초과·웹훅 실패·뮤즈 미설정)은 `question_route`의 자체 이유 문구 그대로, 안 건드림.
- 문서함 줄은 기존대로 `루시에게 올림 (actor): … - 이유: <note>`.
- 테스트: test_hermes의 note 없던 호출에 note 추가, 새 `test_hermes_escalate_to_lucy_needs_note`(없음·빈칸·공백 모두 400, 단계 그대로, 웹훅 0번, note 주면 200).

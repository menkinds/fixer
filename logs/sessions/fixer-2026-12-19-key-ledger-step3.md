# 키 대장 분리 3단계 (2026-12-19)
- 저장소 전체 검색: 죽은 키 7개는 config.py·.env.example 외에 코드가 읽지 않음. 테스트 두 곳(test_flow, test_mcp_dispatch)은 "보내지 않음"을 확인하려고 환경 변수만 설정(그대로 둠). README.md의 `FIXER_HOOK_URL_COMPANY` 문구 정리.
- 제거: FIXER_WAKE_URL/KEY(+_COMPANY), FIXER_HOOK_URL/SECRET_COMPANY, FIXER_GBRAIN_TOKEN (.env.example, SECRET_KEYS, PLAIN_KEYS). 쓰는 키(GBRAIN_URL, GBRAIN_AGENTS_TOKEN, HOOK_URL, HOOK_SECRET)는 유지.
- MUSE_ANSWER_TIMEOUT_MIN → FIXER_MUSE_ANSWER_TIMEOUT_MIN: 새 이름 먼저, 없으면 옛 이름. ALL_KEYS에는 새 이름만(예제 일치 테스트). 옛 이름 폴백 테스트 추가.
- deploy/hermes/README.md에 API_SERVER_KEY 설명(값 없음) 추가.

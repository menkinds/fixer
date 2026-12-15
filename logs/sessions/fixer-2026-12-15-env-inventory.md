# 환경 키 인벤토리와 키 대장 초안 (2026-12-15)

- 요청: menkinds 개인 저장소의 모든 환경 키를 모아 secret/setting/infra/dead로 나누고 키 대장 초안 작성. 앱 코드는 안 바꿈.
- 한계: 이 러너에는 GitHub 인증이 없어 clone이 되는 저장소는 macromium뿐. secret-tokens 포함 16개는 `could not read Username`으로 실패. GBrain MCP도 401이라 레포 목록 노트를 못 읽고 Lara 발굴 문서의 목록을 씀. `gh`는 쓰지 않음.
- 읽은 곳: fixer(`synology/`, `deploy/hermes/`, workflow, debug.yml), macromium.
- 결과: 84키(fixer 71 + hermes 13 + macromium 0). secret 23, setting 37, infra 16, dead 7, unsure 1. 대장 묶음 12개 + 못 찾은 5개. LEAK 0.
- 알아낸 것: fixer는 거의 모든 값을 쓸 때마다 `os.environ`에서 읽음(`load_settings()`도 매번) → DB 값을 읽게 바꾸면 재시작 없이 반영. 시작 때만 읽는 것은 PORT·BIND_HOST·ENABLED·SCHEDULER_INTERVAL. `kv` 표가 이미 있음.
- 죽은 키 7개: FIXER_WAKE_*(4), FIXER_HOOK_*_COMPANY(2), FIXER_GBRAIN_TOKEN.
- 산출물: `docs/env-inventory/2026-12-15.md`. 표 행은 `.env.example`·`config.py`에서 스크립트로 만들어 일치 확인(68행).
- 테스트 없음(문서만 변경). 비밀 값은 보지도 적지도 않음.

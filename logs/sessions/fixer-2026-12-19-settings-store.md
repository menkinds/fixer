# 2026-12-19 키 대장 분리 1단계: 설정 저장소와 읽기 도우미

- 새 `synology/app/settings_store.py`: `app_settings(key, value, updated_at)` 표(kv와 같은 DB, IF NOT EXISTS), `get`(db → os.environ → config.DEFAULTS → ""; 빈 문자열은 미설정), `source`, `set`, `delete`.
- 허용 목록 = DEFAULTS + PLAIN_KEYS + OPTIONAL_KEYS 에서 비밀 키와 FIXER_PORT/BIND_HOST/DATA_DIR 제외. 비밀·미등록 키 `set`/`delete`는 `SettingsError`. `set`은 config.validate로 값도 검사.
- db 읽기 실패 시 예외 없이 env·기본값으로 넘어감.
- 비밀 아닌 설정의 `os.environ` 읽기를 `settings_store.get`으로 교체(attachments, flow, hermes_status, lucy_webhook, nas_runner, oauth, pending, question_route, repo_pick, scheduler, spec_prompt, tachikoma). 비밀 읽기는 그대로. FIXER_OAUTH_ALLOWED_EMAILS는 .env에 남김.
- `config.load_settings()`/`validate()`는 env 인자가 없을 때 StoreEnv(비밀 아닌 키만 store 경유)를 씀. 검증 규칙 그대로.
- 스케줄러: 스레드 항상 시작, 매 틱 `enabled()`·`interval()`을 읽음. 꺼져 있으면 틱은 아무것도 안 함. 보조 스레드는 처음 켜질 때 시작, 폴백·GitHub 루프는 꺼지면 건너뜀(flow 새로고침은 한번 시작되면 계속).
- `scheduler.start()`는 이제 항상 True. 기존 테스트 2개 갱신, `tests/test_settings_store.py` 추가.
- 작업 중 작업 트리가 두 번 초기화되어 같은 내용을 다시 적용함.
- 화면(/settings)과 죽은 키 정리는 2·3단계.

# 2026-12-19 키 대장 분리 2단계: /settings 화면

- 새 파일: synology/app/settings_view.py, templates/settings.html, tests/test_settings_page.py
- 바뀜: ui.py(GET/POST /settings, owner_gate + 같은 출처 검사), icons.py(settings), base.html(내비), test_header_nav.py(9칸)
- 저장은 settings_store.set만 사용(두 번째 저장소 없음). 잘못된 값은 저장하지 않고 칸 옆에 오류.
- FIXER_TELEGRAM_CHAT_ID는 config.SECRET_KEYS라 저장소가 거부함 → 편집 칸 없이 비밀 목록에만 표시.
- 테스트: 전체 85개 파일을 3조각으로 나눠 실행, 전부 통과(시간 제한 때문에 한 번에는 못 돌림). 브라우저 미확인.

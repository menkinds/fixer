# 2026-12-19 /settings 화면 (키 대장 분리 2단계) — 중단

- 요청: GET/POST /settings 화면 추가(비밀 아닌 설정 편집).
- 확인: synology/app/settings_store.py가 현재 브랜치와 origin의 모든 브랜치에 없음(git cat-file로 전부 확인). git 기록에도 문서 외에는 settings_store 흔적 없음.
- 판단: 지시대로 두 번째 설정 저장소를 만들지 않고 코드 변경 없이 중단.
- 다음: 1단계(settings_store.py, app_settings 테이블) 브랜치가 병합되거나 알려지면 그 위에서 재요청.

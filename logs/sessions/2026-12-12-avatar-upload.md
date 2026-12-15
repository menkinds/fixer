# 2026-12-12 관리자 탭 아바타 올리기

- `avatars.py`: 올린 그림(`<FIXER_DATA_DIR>/avatars/<id>.<png|jpg|webp>`) → 기본 PNG → "" 순서. 매직 바이트로 형식 확인, 2MB 제한, id는 `[a-z0-9_-]{1,30}`.
- `ui.py`: `GET /avatars/<id>`, `POST /agents/avatar/<id>`(올리기, `action=reset`이면 기본으로). 소유자 확인(`owner_gate`)과 `same_origin` 검사는 다른 관리자 동작과 같음. 목록은 홈 흐름과 같은 id(lucy·tachikoma + `flowsvg.agent_groups`).
- `agents.html`: "에이전트 아바타" 구역. 아이콘 `image`·`upload` 추가.
- URL에 `?v=<mtime_ns>`. 새 .env 키·Dockerfile·compose 변경 없음(데이터 폴더는 이미 /app-data 볼륨).
- 결정: 한글 등 ASCII가 아닌 id의 에이전트는 목록에서 뺌(id 규칙). GET /avatars는 다른 페이지와 같이 Access 뒤(앱 안 별도 인증 없음).
- 테스트: tests/test_avatar_upload.py 8개(파라미터 포함), test_avatars·test_oauth_agents·test_package_data·test_header_nav 통과. 전체 pytest는 시간 제한으로 못 돌림.

- 2026-12-12 (관리자 탭 아바타 올리기): 관리자 탭에 에이전트별 그림 올리기·"기본으로". 저장은 `<FIXER_DATA_DIR>/avatars/`(패키지 폴더 안 씀), `avatar_url()`은 올린 그림→기본 PNG→"" 순서에 `?v=mtime`, 서빙 `GET /avatars/<id>`. 매직 바이트 검사(png·jpg·webp), 2MB, id `[a-z0-9_-]`, 소유자+Origin 검사. 새 `tests/test_avatar_upload.py` 통과 + 관련 테스트 통과. 전체 pytest·브라우저 표시·실제 NAS 볼륨 유지는 미확인. (logs/sessions/2026-12-12-avatar-upload.md)

# /hermes 500: ops_rules_default.md 패키지 누락 (2026-12-17)

- 원인: `pip install .`가 pyproject package-data에 없는 `app/ops_rules_default.md`를 site-packages에 안 넣음 → `mcp.ops_rules()` FileNotFoundError → GET /hermes 500.
- 수정: package-data에 `ops_rules_default.md` 추가(Dockerfile 미변경). `ops_rules()`는 기본 파일이 없으면 경고 로그 + 빈 text로 같은 키(text, updated_at, updated_by) 반환.
- 테스트: `tests/test_package_data.py`에 app/ 아래 모든 비-.py 파일이 패턴에 맞는지 검사 + 기본 파일 없을 때 ops_rules() 통과, `tests/test_hermes_status.py`에 GET /hermes 200 확인.
- 확인: 임시 venv `pip install ./synology` 후 site-packages/app/에 ops_rules_default.md·schema.sql·spec_template.md 존재. 관련 테스트 22개+3개 통과. 전체 스위트는 10분 넘어 끝까지 못 돌림.

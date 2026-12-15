# 2026-12-15 README 링크 수정

- 문제: README_CLAUDE.md의 `[[fixer-2026-12-14-ui-guard]]`에 맞는 파일이 없음. 실제 파일은 `logs/sessions/2026-12-14-ui-guard.md`.
- 한 일: 링크를 `[[2026-12-14-ui-guard]]`로 고침. 로그 파일 이름은 그대로. 기록은 지우거나 줄이지 않음.
- 다른 깨진 링크: 없음 (고유 링크 전부 확인).
- 새 테스트 `tests/test_readme_links.py`: 모든 각에 `logs/sessions/<name>.md`가 있는지 확인하고 없는 이름을 메시지에 나열.

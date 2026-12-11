# 2026-12-11 repo_wait: 전체 저장소 집합으로 동시 실행 막기

- `synology/app/automerge.py`: `repo_set(task)`(repo + extra_repos, 빈 값 제외, 공백 제거) 추가. `repo_wait`가 실행/전송 중 작업과 열린 PR 단계 모두 집합 교집합으로 비교(양방향). 대기 문구는 그대로, 겹친 저장소 이름을 넣음.
- `tests/test_automerge.py`: 실행 중 5경우, PR 단계 4경우 파라미터 테스트 추가.
- `FIXER_MAX_CONCURRENT`, 다른 배차 규칙은 안 바꿈.
- 결정: 저장소 이름 비교는 기존처럼 정확히 같은 문자열(공백만 제거).

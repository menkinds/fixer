# 2026-12-11 — 막고 있는 PR을 고치는 작업은 저장소 대기를 건너뜀

- 문제: PR #139의 pytest가 빨갛고, 그 PR을 고치는 새 작업이 `waiting_repo`에 걸려 교착.
- 선택: 새 선택 필드 `tasks.fix_pr`(PR 번호 또는 GitHub PR URL). 안전한 마이그레이션(`NEW_COLUMNS`로 컬럼 추가, 기존 데이터 유지).
  프롬프트의 브랜치 이름으로 추정하는 방식은 안전하지 않아 넣지 않음.
- `automerge.repo_wait`: 열린 PR 단계 막음에서, 그 PR이 `fix_pr`와 같으면 건너뜀. 번호만 쓰면 작업 저장소 집합 안의 PR만 일치.
  실행·전송 중 작업 막음은 그대로라서, 같은 저장소에서는 한 번에 한 작업만 돈다(같은 PR 수정 작업도 하나만).
- MCP `create_task`/`update_task`에 `fix_pr` 추가. 작업 화면에 "막고 있는 PR을 고치는 작업이라 기다리지 않습니다" 표시.
- 테스트: tests/test_automerge.py에 일반 작업 대기·대상 PR 통과·다른 PR 대기·한 번에 하나·검증 추가.

- 2026-12-11 (PR 수정 작업은 저장소 대기 건너뜀): 새 `tasks.fix_pr`(번호/URL)가 막고 있는 열린 PR이면 `waiting_repo`를 건너뜀(실행 중 작업 잠금은 유지). MCP create/update_task·작업 화면 안내 추가. 새 테스트는 test_automerge.py. (logs/sessions/2026-12-11-fix-pr-skips-repo-wait.md)

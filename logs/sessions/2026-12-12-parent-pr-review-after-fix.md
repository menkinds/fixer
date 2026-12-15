# 2026-12-12 고치는 PR이 들어간 뒤 부모 PR을 다시 검토로

- 문제: CI 수정 작업(`fix_pr`)의 PR이 부모 PR 브랜치에 병합돼도, 부모 작업은 이미 done이라 아무도 부모 PR을 다시 보지 않았다(#158 사례). 같은 저장소 작업은 `waiting_repo`로 계속 기다렸다.
- 설계: 스케줄러가 이미 도는 `automerge._refresh_pr_state`(열린 review PR)에 `_review_after_fix` 추가.
  - 조건: `fix_pr`가 이 PR을 가리키는 done 작업이 있고, 그 작업의 PR이 병합됨(또는 PR 없이 브랜치에 직접 push).
  - 부모 CI가 돌고 있으면 아무것도 안 하고 다음 틱에 다시 본다(이벤트를 버리지 않음). 초록이면 `lucy_webhook.notify`로 `needs_review` 이벤트 1번(job_id `<부모 job>+fix:<수정 작업 id>`, 중복은 `lucy_events`가 막음). 빨강이면 기존 `_review_stall` 규칙에 맡김.
  - FIXER는 병합하지 않는다. 병합은 루시와 기존 병합 규칙(소유자 OK 등)대로.
  - 부모 PR이 이미 병합·닫힘이면 `_refresh_pr_state` 앞쪽 분기에서 끝나므로 이벤트 없음.
- `waiting_repo` 안내: review 단계 PR이 막고 있으면 `· PR #158: CI 통과, 머지 대기`(또는 CI 확인 중 / CI 실패, 수정 필요 / CI 시간 초과, 확인 필요)를 붙임. 값은 파이프라인 `ci_result`에서 읽음(GitHub 호출 없음).
- 새 .env 키 없음.
- 테스트: 전체 pytest 739개 통과(백그라운드, 37분). tests/test_automerge.py에 8개 추가(병합 → 이벤트 1번·중복 없음, 직접 push, CI 대기 후 재시도, 안내문, 부모 병합/닫힘, 수정 PR 미병합, fix_pr 없음).
- 미확인: 실제 GitHub·루시 웹훅 연동, NAS 배포.

- 2026-12-12 (수정 PR 병합 뒤 부모 PR 다시 검토): `automerge._review_after_fix`가 CI 수정 작업의 PR이 부모 PR 브랜치에 병합(또는 직접 push)되면, 부모 CI가 끝나 초록일 때 루시에게 `needs_review` 이벤트를 1번 보냄(CI 진행 중이면 다음 틱에 재시도, 병합은 FIXER가 안 함). `waiting_repo` 안내에 `PR #N: CI 통과, 머지 대기` 등 부모 PR 상태 추가. 새 테스트 8개 포함 전체 pytest 739개 통과. 실제 GitHub·루시 연동은 미확인. (logs/sessions/2026-12-12-parent-pr-review-after-fix.md)

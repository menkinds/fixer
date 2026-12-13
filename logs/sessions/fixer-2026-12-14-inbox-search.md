# 작업함 검색·저장소 필터와 작업 뒤 목록 복귀 (2026-12-14)

- `db.page_tasks(q=, repo=)`: SQL에서 제목·저장소·번호 앞부분(8자 이상) 검색(대소문자 무시, %·_는 글자 그대로, 100자 제한), repo는 정확히 일치 또는 extra_repos 안에 포함(owner/name 형식이 아니면 무시).
- `inbox_url()`이 q·repo를 유지. lane.html에 검색 폼(role=search), 결과 줄, 빈 결과 안내(`search-x` 아이콘 추가).
- `_safe_next`, `_back`, `MSG_TEXT`: 작업 카드가 `?next=`를 달고, task.html 모든 폼이 next를 hidden으로 보냄. 처리 뒤 next로 303 이동하고 `msg` 코드(saved/done/closed/reopened/resent/approved)를 붙임. 모르는 코드는 표시 안 함. next가 없으면 옛 이동 그대로.
- `repo_choices`가 전체 행 대신 `db.task_repos`(DISTINCT repo)를 읽음(작업함이 긴 열을 안 읽는 test_ui_cost 규칙 유지).
- 새 테스트: tests/test_inbox_search.py, tests/test_task_next.py.
- 남은 일: 실패한 POST가 작업 화면을 다시 그릴 때는 next가 폼 값이라 "인박스로" 링크가 기본(/lane)으로 돌아감. 브라우저 확인 안 함. 전체 pytest는 시간 제한으로 일부만 돌림.

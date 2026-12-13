# fixer 2026-12-13 runner d79cbc: 주인 결정 탭과 질문함 표시

## 한 일
- 모델: 새 상태 대신 불리언 열 `tasks.owner_only`(INTEGER, 기본 0)를 골랐다. 이유: 상태 CHECK를 바꾸려면 tasks 표를 다시 만들어야 하고, 상태는 발송·자동 병합·표시 코드 여러 곳이 쓴다. 열 추가는 `ALTER TABLE` 한 번이다. 보류·새 작업 같은 기존 상태는 그대로 둔다.
- 발송: `db.is_eligible`이 `owner_only`면 항상 False. 첫 발송, 재시도, `claim_task`, `list_eligible` 모두 이 함수를 거친다.
- 작업 목록: "주인 결정" 구역(아이콘 `user-round-check`)을 상위 전달·실패와 보류 사이(곧 진행중 뒤, 보류 앞)에 추가. 요약줄에도 개수. 열린 owner_only 작업(done/closed/archived/running/queued 제외)만 이 구역에, 나머지 구역에서는 뺌. 100개씩 서버 쪽 쪽매김(`page_owner`).
- 질문함 '용용이 답할 질문' 열린 목록: 소유자 질문과 owner_only 작업을 UNION으로 합쳐 100개씩 쪽매김. 작업 카드에는 "작업" 배지와 작업 링크, 메모 칸과 "완료" 버튼. `POST /questions/owner-task/{id}/answer`: 메모가 있으면 본문 끝에 `[owner 날짜 KST]` 머리말로 붙이고(수정 이력도 기록) 상태를 done으로. `owner_answered` 웹훅과 문서함 기록을 task_id와 함께 보냄(웹훅 본문에 `owner_task: true`). 헤더 질문 배지도 센다.
- MCP: `create_task`·`update_task`에 `owner_only`(boolean) 추가, 설명에 적음. repo·prompt 없이 만들 수 있음. 불리언이 아니면 400. Hermes는 설정 불가(403).
- 이전: `db.migrate_owner_tasks()`가 제목이 `[주인 할 일]`로 시작하는 열린 작업에 표시. 시작 때 `run_startup_migrations`에서 실행. 두 번째 실행은 0건. done/closed/archived는 안 건드림.
- 레인: MCP는 기존 레인 검사(403)를 그대로 씀. 새 코드는 레인 열을 바꾸지 않음.

## 바꾼 파일
synology/app/db.py, schema.sql, ui.py, mcp.py, lucy_webhook.py, templates/questions.html, templates/task.html, tests/test_owner_tasks.py(새 파일)

## 확인
- tests/test_owner_tasks.py 10개 통과(발송 안 함, 탭, 질문함 목록, 답변·웹훅, 이전 2회, 회사 레인).
- 관련 12개 파일 130개 통과(inbox, question, owner, tasks, priority, paging, mcp_dispatch, 이전 테스트).
- 전체 pytest는 안 돌림: 한 번에 돌리면 10분 제한을 넘고 사람이 긴 실행을 중단함. 나머지 파일은 미확인.
- 브라우저 표시는 미확인.

## 남은 일
- REST `/api/tasks`는 owner_only를 받지 않음(MCP만 요구됨).
- 작업 화면에서 owner_only를 켜고 끄는 입력은 없음(MCP로만).
- 기존 `[주인 할 일]` 작업은 NAS 앱 재시작 때 자동 표시됨(추정).
- 세션 중 브랜치가 새 커밋(#170)으로 바뀌어 수정을 한 번 다시 적용함.

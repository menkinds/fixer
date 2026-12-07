# fixer README_CLAUDE에서 옮긴 기록 2026-12

## 날짜별 구역 — 2026-12-07에 옮김

## 이전 작업 (다시 보내기, 2026-12-06)
- 한 일: 작업 상세에 '다시 보내기'(Lucide `send`, confirm 한 번)와 MCP `resend_task(id)`. 둘 다 `db.resend_task` 한 함수를 씀. status `escalated`/`failed` 이거나 dispatch_status `failed`일 때만(running·queued·done·closed는 409). 리셋: status `new`, triage 비면 `now`, dispatch_status·retry_count·next_attempt_at·dispatch_note·job_id(+claimed_by) 비움. 제목·본문·prompt·repo·base·timeout·첨부는 그대로. 훅은 직접 안 부르고 `tachikoma.kick()`만.
- 문서함: 보낼 때마다 kind `other`, note `다시 보내기: 이전상태 -> new · 제목` 한 줄(UI actor owner, MCP actor는 토큰). 레인 권한은 `_task_for` 그대로. UI는 `POST /{lane}/tasks/{id}/resend`.
- 판단: triage가 `later`/`prep`이어도 `now`가 아니면 그대로 두는 대신 status를 `new`로 하므로 triage가 `later`면 dispatcher가 안 집음(필요 시 triage 수정).
- 바뀐 파일: `synology/app/{db,ui,mcp}.py`, `templates/task.html`, `tests/{test_resend_task.py(새),test_oauth.py}`(도구 수 `len(mcp.TOOLS)`=15).
- 확인: 전체 pytest 322개 통과. 브라우저 확인은 못 함. 새 env 없음, 재빌드 필요. 작업 9c8680c1은 배포 후 이 버튼으로 다시 보내면 됨.

## 최신 작업 (질문함 배지·탭 이름·탭 순서, 2026-12-06)
- 한 일: (1) 헤더 질문함 아이콘(Lucide `circle-help`)에 빨간 배지(`.qbadge`). 열린 질문 수(루시 탭 + 용용이 탭), 9 넘으면 `9+`, 0이면 배지 없음. 모든 페이지 헤더에 보임. (2) 탭 '용진이 답할 질문' → '용용이 답할 질문', 안내문도 맞춤. (3) 탭 순서: 용용이(왼쪽) · 루시(오른쪽). `/questions` 기본 탭 = owner(용용이). 잘못된 `to` 값도 owner.
- 분리 규칙(내 판단): 회사 화면 `/company/*`는 회사 질문만 센다. 개인 화면은 개인 + 작업에 안 묶인 질문. 레인 없는 페이지(홈·질문함·문서함)는 전체(질문함 목록과 같은 수).
- 코드: `ui.open_question_badge(lane)`(Jinja 전역), `templates/base.html` 헤더, `templates/questions.html`.
- 바뀐 파일: `synology/app/ui.py`, `templates/{base,questions}.html`, `tests/test_question_badge.py`(새), `tests/test_owner_questions.py`·`tests/test_questions.py`(탭 이름·기본 탭 기대값).
- 테스트: `env -u PYTHONPATH python3 -m pytest -q -n 4`. 배지 보임/숨김·숫자·9+·탭 이름·순서·기본 탭 확인.
- 남은 일: 400px·데스크톱 눈으로 확인(브라우저 없음). (아래 병합 작업에서 홈 도표 문구도 바꿈) 다른 PR(질문 라우팅)과 같은 파일이 겹치면 main 병합 필요(이 환경에서 열린 PR 목록은 못 봄; origin/main은 #48 그대로였음).

---
# 이전 기록

## 최신 작업 (루시 질문함 통합: ask_lucy·withdraw_owner_question, 2026-12-06)
- 한 일: 모든 에이전트 질문이 먼저 '루시가 답할 질문'으로 감. 루시가 용진이 필요한 것만 ask_owner/escalate로 올리고, 필요 없어진 용진 질문은 거둠.
- MCP `ask_lucy(title, body, agent, task_id, repo, pr)`: 유효한 에이전트 토큰 모두 가능. 레인은 토큰 레인(루시 토큰은 task_id의 레인, 없으면 personal). 회사 토큰은 개인 질문을 만들지도(task_id가 개인이면 403) 읽지도 못함. 루시 토큰은 전부 읽음. 카드에 질문한 에이전트 이름 표시. HTTP `POST /api/questions`(같은 함수 `mcp.ask_lucy`, 레인 토큰 인증).
- 웹훅: 새 루시 질문(ask_lucy·HTTP·라라 잡 `## 질문`)마다 `question_asked`(question_id, agent, lane, task_id)를 기존 루시 웹훅에 보냄(서명 같음). 라라 잡 질문은 질문마다 한 번(`claim_webhook("q:<id>")`).
- `answer_question`: 훅 잡 없는 질문도 됨. close=답만 저장. escalate=owner_questions 목록에 질문 생성(옛 `[확인]` 작업 안 만듦, 훅 잡 질문도 동일 — 내 판단: [확인] 작업은 이미 owner_questions로 옮겼음). 응답에 `owner_question`. follow_up은 job_id 있는 질문만, 아니면 400.
- MCP `withdraw_owner_question(id, note)`: 양 레인 토큰(루시)만. status `withdrawn`, 열린 목록에서 빠지고 보관함에 '루시가 거둠'+메모. `list_questions` status enum에 withdrawn 추가(to=owner 전용, to=lucy에 쓰면 400). 도구 수 14→16.
- 화면: 탭마다 '보관함 보기 (N)' 링크 → `/questions?to=X&view=archive`(답변·거둔 질문, 루시 쪽은 답변·에스컬레이션). 목록은 SQL로 100개씩 `?page=N`, Lucide chevron 이전·다음. 탭 이름·순서·헤더 배지는 안 바꿈. 옛 `page_archive`·`<details>` 보관함은 없앰.
- DB: `questions` 테이블 task_id NULL 허용 + body/agent/lane/repo 열, `owner_questions`에 withdrawn 상태·withdrawn_note/at. 옛 DB는 `init_db`가 복사-삭제-이름변경으로 자동 이전(`db._rebuild_questions_if_old`, 옛 질문은 agent=lara, lane·repo는 작업에서 채움). NAS 재배포 때 한 번 돌고, 이전 전 DB 백업 권장.
- 바뀐 파일: `synology/app/{db,mcp,api,lucy_webhook,scheduler,ui,events,icons}.py`, `schema.sql`, `templates/questions.html`, `tests/{test_ask_lucy(새),test_questions,test_oauth}.py`. 새 env 없음.
- 확인: 새 테스트(레인 규칙, question_asked 웹훅, 훅 없는 close/escalate, follow_up 오류, 거두기 권한, 보관함, 쪽 나누기, 옛 DB 이전) 통과. 전체 pytest 328개 통과.
- 남은 일: NAS 배포 후 브라우저 확인. `ask_lucy`용 텔레그램 알림은 없음(필요하면 events.record 추가). 루시 측 웹훅 수신기가 `question_asked`를 처리하도록 해야 함. MCP `list_questions`는 아직 쪽 나누기 없음.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

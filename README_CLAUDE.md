# README_CLAUDE (/save)

## 최신 작업 (PR #46 충돌 해결, 2026-12-06)
- 한 일: PR #46(작업 닫기·다시 열기, #44 대체)에 origin/main(#45 도표 다시 그림)을 병합. 충돌은 README_CLAUDE.md뿐, icons.py는 자동 병합(양쪽 아이콘 모두 유지: crown·github + circle-x·rotate-ccw).
- MCP 도구 수 `len(mcp.TOOLS)` = 14, tests/test_oauth.py도 14.
- 코드 변경 없음(병합만).

## 최신 작업 (작업 닫기·다시 열기, 2026-12-06)
- 한 일: 작업 상세에 '완료'(done)·'종료'(closed) 버튼(Lucide `check`, `circle-x`)과 done/closed 작업용 '다시 열기'(`rotate-ccw`). 각각 confirm 한 번. 닫으면 목록의 '완료·종료'로 감. 상태가 done/closed가 아닌 모든 작업(new/held/failed/escalated/running 등)에 보임.
- 실행 중(`running`)이면 경고 문구만 보이고 닫기는 허용. 라라 작업은 멈추지 않음(job_id·claimed_by 그대로).
- 다시 열기: status `new`, dispatch_status·retry_count·next_attempt_at 비움. dispatcher가 job_id가 남아 있으면 다시 안 집으므로 job_id·claimed_by도 비움(내 판단). triage가 `now`가 아니면 인박스에서 대기.
- 코드: `db.set_task_status`(done/closed는 done/closed가 아닌 곳에서만, new는 done/closed에서만, 아니면 409), UI `POST /{lane}/tasks/{id}/status`(form `status`), MCP `close_task(id, status done|closed|new, note?)`(update_task는 안 바꿈). 레인 권한은 `_task_for` 그대로(다른 레인 403). 도구 수 13→14.
- 문서함: 닫기·다시 열기마다 `task_closed` 한 줄(actor owner/lucy/lara/motoko, 텔레그램 없음).
- 바뀐 파일: `synology/app/{db,ui,mcp,icons}.py`, `templates/task.html`, `tests/{test_close_task.py(새),test_oauth.py(도구 수)}`. 새 env 없음. NAS 재빌드 필요.
- 확인: 새 테스트 7개 통과. 전체 pytest 281 passed. 브라우저 렌더·confirm 창은 직접 못 봄.
- 병합: PR #44를 origin/main(#43 포함)과 합침. 충돌은 README_CLAUDE.md뿐이라 양쪽 기록을 모두 남김. MCP 도구 수 14(실제 `len(mcp.TOOLS)`)와 test_oauth 일치. 병합 후 전체 pytest 287 passed. 이 브랜치가 #44를 대체하면 PR 본문에 'replaces #44' 표기.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`(느림, 몇 분).

## 질문
none

---
# 이전 기록

## 최신 작업 (작업 흐름 도표를 지휘 체계로 다시 그림, 2026-12-06)
- 한 일: 메인 화면 '작업 흐름'을 위에서 아래로 계급이 보이게 새로 그림. 주인(YongJin) → 대장(루시) → 운영(FIXER: 작업함·질문함·문서함 + 안에 타치코마) → 에이전트(개인/회사 두 그룹, 색 다름) → 저장소·배포(GitHub 레포 → GitHub PR → nas-runner). 왼쪽에 계급 라벨, 높은 계급일수록 큰 노드·밝은 테두리.
- 선: 직선과 직각 꺾임만 사용(곡선 없음). 그룹마다 선 한 줄(오른쪽 줄기 = 타치코마 → 두 그룹, 왼쪽 줄기 = 두 그룹 → GitHub 레포). 루시 검토는 오른쪽 가장자리 되돌림 선(점선, PR→nas-runner 사이에서 루시로). 질문 화살표 두 개('라라 → 루시', '루시 → 용진')는 FIXER 칸 안 작은 칩. 옛 [확인]·루시 웹훅 상자 삭제.
- 에이전트 목록 = 고정 목록(라라, Codex, 탈리아, 키위, 레베카 / 모토코, 쿠사나기, 바토) + 메인 카드와 같은 `flow.state()["agents"]`(루시·타치코마 제외), 이름/별칭으로 중복 제거. 새 에이전트는 코드 수정 없이 '개인' 그룹에 나타남(회사로 보내려면 `flowsvg.FIXED_COMPANY`에 추가).
- 숫자 배지: 질문함(열린 질문), YongJin(용진이 답할 질문 = escalated), 라라(실행 수·사용량), 루시(사용량). sub id는 그대로라 home.html 폴링 스크립트 호환.
- 글로우 키 정리: `flow.state` glow의 `hook`/`webhook`/`confirm` 제거(노드 없음) → lara/inbox/you.
- 분리 규칙: 도표는 개인 메인(`/`)에만 있음. 회사 화면에는 넣지 않음(테스트로 확인).
- 바뀐 파일: `synology/app/{flowsvg,flow,icons}.py`(crown·github 아이콘 추가), `templates/{base,home}.html`(옛 wide/narrow CSS 삭제), `tests/test_flow.py`.
- 브라우저 렌더는 이 환경에 렌더러가 없어 직접 못 봄(SVG XML 유효성과 문자열 테스트만). NAS 배포 후 400px/데스크톱 눈으로 확인 필요. 새 env 없음, 재빌드 필요.

## 질문
none

---
# 이전 기록

## 최신 작업 (훅 HTTP 400: 이미지 첨부 작업, 2026-12-06)
- 원인(추정, 훅 쪽 로그는 못 봄): #29가 1 MiB까지 이미지를 base64로 프롬프트에 넣음. 643 KB JPEG → 약 860 KB 프롬프트가 훅에 가서 400. 그걸 재시도 3번 → `escalated`.
- 고침: (1) 이미지는 먼저 긴 변 1280px·JPEG q80으로 줄이고, 안 되면 1024/800/640으로 더 줄임(`attachments.shrink_image`, Pillow). 기본 inline 한도 1 MiB → 60 KiB(`FIXER_ATTACHMENT_INLINE_MAX_BYTES`, .env.example 갱신). 그래도 크면 inline 안 하고 링크 + 짧은 안내문. 전체 프롬프트가 100 KB 넘으면 링크로 대체(`tachikoma._outgoing_prompt`). (2) 훅 4xx(408·429 제외)는 재시도 없이 바로 `escalated`(`db.release_failed_send(final=True)`). (3) dispatch_note에 요청 크기와 짧은 오류 본문 기록(URL·비밀값 제거). (4) 작업 상세·목록에 '상위 전달' 옆 한국어 사유(`ui.dispatch_reason`).
- pyproject 의존성에 `pillow>=10` 추가(Dockerfile은 그대로, `pip install .`로 설치됨). NAS 재빌드 필요.
- 바뀐 파일: `synology/app/{attachments,tachikoma,db,ui}.py`, `templates/{task,lane}.html`, `synology/.env.example`, `synology/pyproject.toml`, `tests/test_hook_attachment_limits.py`(새), `tests/test_mcp_dispatch.py`(403 노트 기대값).
- 작업 9c8680c1…은 이미 escalated. 새 코드가 배포된 뒤 사람이 다시 보내야 함(자동 재시도 없음).

## 질문
none

---
# 이전 기록

## 최신 작업 (메인 화면 공간 선택 블록 제거, 2026-12-06)
- 한 일: 메인(`/`) 위쪽의 'FIXER' 제목, '공간을 고르세요…' 문구, 큰 파란 개인/회사 버튼 블록을 지움. 에이전트 섹션이 맨 위로 올라옴. 헤더(로고+아이콘)의 개인/회사 링크는 그대로.
- 정리: 이 블록만 쓰던 CSS `.homebtns*`(base.html) 삭제. JS는 이 블록 전용이 없어 그대로.
- 바뀐 파일: `synology/app/templates/{home,base}.html`, `tests/test_flow.py`(새 테스트: 문구 없음, 에이전트 섹션·헤더 링크 있음).
- 확인: 전체 pytest 274 passed. 브라우저로 400px/데스크톱 렌더는 직접 못 봄(남은 레이아웃은 기존 `.wide`/`.gcards` 그대로, 템플릿 렌더만 테스트).
- 새 env·아이콘 없음. NAS 재빌드 필요.

## 질문
none

---
# 이전 기록

## 최신 작업 (회사 레인 보관 → 종료 이전, 2026-12-06)
- 한 일: #40의 이전을 두 레인 모두로 넓힘. `db.migrate_archived_to_closed`(옛 이름 `migrate_personal_archived_to_closed`는 별칭으로 남김). 앱 시작 때 `run_startup_migrations`에서 실행.
- 규칙: `archived` → `closed`, updated_at만 now로 갱신. `edff030628c841a096330af1c7145575`는 제외. 한 트랜잭션. 재실행은 0건.
- 문서함: 1건 이상 옮기면 `other/info`, actor `system` 한 줄(옮긴 건수 포함, 텔레그램 없음). 개인은 #40에서 이미 옮겨졌으니 첫 실행은 회사 1건 정도.
- 바뀐 파일: `synology/app/db.py`, `tests/test_archived_to_closed.py`(회사 archived가 closed로, edff0306 그대로, 두 번째 실행 0건). 새 env 없음. NAS 재빌드 필요.
- 질문: 없음.

---
# 이전 기록

## 최신 작업 (개인 레인 보관 → 종료 이전, 2026-12-06)
- 한 일: 개인 레인 `archived` 작업을 모두 `closed`(완료·종료 섹션)로 바꾸는 멱등 이전 `db.migrate_personal_archived_to_closed`. 앱 시작 때 `run_startup_migrations`에서 [확인] 이전 다음에 실행.
- 규칙: status와 updated_at(now)만 바뀜. 회사 레인과 `edff030628c841a096330af1c7145575`는 제외. 한 트랜잭션. 재실행은 0건(archived가 없으므로).
- 문서함: 1건 이상 옮기면 `other/info`, actor `system` 한 줄(텔레그램 없음). 0건이면 기록 없음.
- UI: 빈 섹션은 템플릿이 이미 숨김(인박스만 예외)이라 '보관'이 비어도 정상. `archived` 상태 코드는 그대로 둠.
- 바뀐 파일: `synology/app/db.py`, `tests/test_archived_to_closed.py`(새). 새 env 없음. NAS 재빌드 필요.
- 확인: 전체 pytest 273 passed.
- 주의: [확인] 이전이 먼저 돌아 개인 레인 `[확인]` 보관 작업은 질문함으로 가고, 나머지만 closed가 됨. 그래서 실제 이동 수는 45보다 적을 수 있음.
- 질문: 없음.

---
# 이전 기록

## 최신 작업 (용진이 답할 질문 탭 500 수정, 2026-12-06)
- 증상: `/questions?to=owner`가 Internal Server Error.
- 원인: 템플릿 `owner_archive|sort(attribute='answered_at')`. #38로 이전된 done/archived 행은 `answered_at`이 NULL이라 NULL과 문자열을 비교하다 `TypeError`. 보관함에 이전 행이 1건 + 답한 행이 1건 이상이면 터짐(탭 열린 질문 수와 무관, 페이지 전체 500). 루시 탭 보관함도 같은 정렬이라 같은 위험이 있어 함께 고침. MCP `list_questions`는 이 정렬을 안 써서 정상이었음.
- 고침: 정렬을 `ui._archive_order`(Python, answered_at 없으면 created_at 기준 최신순)로 옮기고 템플릿 sort 제거. 이전 행은 답변/답변시각이 비면 그 줄을 숨김. try/except 없음.
- 바뀐 파일: `synology/app/{ui.py,templates/questions.html}`, `tests/test_owner_tab_migrated.py`(새). 새 env·아이콘 없음. NAS 재빌드 필요.
- 확인: 새 테스트(이전 행으로 두 탭·루시 탭 200, 답변 후 보관함 이동) + 전체 pytest 270 passed.
- 질문: 없음.

---
# 이전 기록

## 최신 작업 ([확인] 작업 → 용진이 답할 질문 이전, 2026-12-06)
- 한 일: 개인 레인 `[확인]`으로 시작하는 작업을 `owner_questions`로 옮기고 원본 작업을 삭제(용진 승인 2026-12-06 11:41 KST). `db.migrate_confirm_tasks`, 앱 시작 때 `db.run_startup_migrations`(app.py lifespan, init_db 직후).
- 규칙: 상태가 done/archived면 `answered`(보관함, answer 비움), 아니면 `open`. title/body/repo/pr(=pr_url)/created_at 유지, task_id NULL. 제외 id `edff030628c841a096330af1c7145575`, 회사 레인 안 건드림. 한 트랜잭션.
- 멱등: `owner_questions.source_task_id`(새 컬럼, 유니크 인덱스, 기존 DB는 init_db가 ALTER). 이미 행이 있는 task id는 건너뜀. 원본이 삭제되므로 재실행은 0건.
- 문서함: 1건 이상 옮기면 `events.record("other","info",actor="system",notify=False)` 한 줄. 텔레그램은 안 보냄(선택, 추정). 0건이면 기록 없음.
- 삭제 시 함께 지움: 그 작업의 questions/attachments/opinions/queue 행(FK 방지). 첨부 파일 디렉터리는 안 지움(남을 수 있음). events는 task_id만 남음.
- 바뀐 파일: `synology/app/{db.py,app.py,schema.sql}`, `tests/test_confirm_migration.py`(새). 새 env 없음. NAS 재빌드 필요.
- 확인: 전체 pytest 269 passed.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

---
# 이전 기록

## 최신 작업 (질문함 두 꼭지: 루시가 답할 / 용진이 답할, 2026-12-06)
- 한 일: `/questions`를 탭 두 개로 나눔. `?to=lucy`(기본, 기존 Lara 질문 + 보관함) / `?to=owner`(Lucy가 용진에게 남긴 질문, 답 입력 폼 + 보관함). 탭에 열린 질문 수 표시. 아이콘 Lucide `bot`, `user-round-check`(새).
- 새 테이블 `owner_questions`(id, task_id?, repo, pr, title, body, status open|answered, answer, answered_at). 기존 `questions` 테이블은 안 건드림. `IF NOT EXISTS`라 NAS 재빌드만 하면 됨.
- MCP `ask_owner(title, body?, task_id?, repo?, pr?)`: 두 레인 토큰(Lucy)만(라라 403). 텔레그램 한 줄(`events.record` 경유) + 문서함 기록(kind `ask_owner`). `list_questions`에 `to=lucy|owner` 추가(기본 lucy, 동작 그대로). `to=owner`는 Lucy 토큰만, status는 open|answered(escalated는 400), 답변 포함. 도구 수 12→13.
- 용진 답변: `POST /questions/owner/{id}/answer`(form `answer`). 보관함으로 이동, 문서함에 `owner_answered` 기록(텔레그램 없음), Lucy 웹훅(`FIXER_LUCY_WEBHOOK_*`, job-end와 같은 URL·secret)에 `{"event":"owner_answered","question_id","title","task_id","repo","pr","answer","answered_at"}` POST. 웹훅이 꺼졌거나 실패해도 답은 저장됨. 이미 답한 질문은 409, 빈 답은 400.
- 바뀐 파일: `synology/app/{schema.sql,db.py,mcp.py,ui.py,events.py,lucy_webhook.py,icons.py}`, `templates/{questions,base}.html`, `tests/{test_owner_questions.py(새),test_oauth.py}`. 새 env 없음.
- 기존 '[확인]' 작업 제안(코드 안 바꿈, 삭제 안 함): (1) 두기를 권장. `escalate_question`(answer_question action=escalate)은 지금도 개인 레인 '[확인]' 작업을 만듦. (2) 이후 Lucy 루틴이 '[확인]' 작업 대신 `ask_owner`를 쓰게 프롬프트를 바꾸면 새 '[확인]'은 안 생김. (3) 이미 있는 '[확인]' 작업은 용진이 확인한 뒤 직접 닫거나, 원하면 `ask_owner`로 옮기고 원본을 닫음. 자동 이전·삭제는 용진 OK 후에만. `escalate`를 `ask_owner`로 바꿀지는 용진이 정할 일.
- 안 한 것/미확인: 브라우저 렌더 확인 안 함(템플릿 렌더는 테스트로만). 루시 루틴 프롬프트 갱신은 루시 담당. 웹훅 수신 쪽(owner_answered 처리)은 루시 루틴 설정 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_owner_questions.py`.

---
# 이전 기록

## 최신 작업 (MCP list_tasks 잘림 수정, 2026-12-06)
- 증상: 루시 토큰 `list_tasks`가 4개만 보임.
- 원인 조사(코드 확인): 서버는 레인별 작업을 전부 돌려줌. 토큰 소유자·생성자·개수·상태 필터 없음(`db.list_tasks`는 lane만 조건). 가장 유력한 원인(추정): 각 행에 `sent_prompt`(base64 이미지 포함 가능, 최대 수 MB)와 긴 `body`가 들어가 응답이 매우 커져 MCP 클라이언트가 중간에서 자름. 실제 NAS 데이터로는 미확인.
- 고침: `mcp._list_tasks`. 목록에서 `sent_prompt` 제외, `body`는 200자로 줄임(전체는 `get_task`). 새 인자: `status`, `triage`(`none`=미지정), `q`(제목 검색), `limit`(1~200), `cursor`. `limit`을 주면 `{tasks,total,next_cursor}` 객체, 안 주면 기존처럼 배열(전부). 정렬은 created_at 최신순. 레인 분리 그대로(라라 토큰으로 company는 403).
- id-제목 불일치(0524d7ed): 코드로 재현 못 함. 목록·`get_task` 모두 같은 행에서 읽음. 작업 제목이 `update_task`로 바뀌었거나 id를 잘못 옮겼을 가능성(추정). 미확인.
- 바뀐 파일: `synology/app/mcp.py`, `tests/test_list_tasks.py`(새). REST `/api/tasks`는 안 바꿈(같은 `sent_prompt` 포함, 필요하면 후속).
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_list_tasks.py`.

---
# 이전 기록

## 최신 작업 (보관함 완료 표시 롤백, 2026-12-06)
- 한 줄: PR #34(질문함 보관함 완료 표시/취소)를 되돌림. `git revert 6c0809e`와 같은 내용.
- 되돌린 것: `questions.done_at` 컬럼(schema.sql, db.init_db ALTER), `db.set_question_done`, `POST /questions/{id}/done`, 보관함 완료 버튼·정렬·흐림 표시, 테스트 1개.
- 결정(추정): 요청이 "롤백"뿐이라 #34 전체를 되돌리는 것으로 해석. #33(보관함 자체)은 유지.
- 주의: NAS의 기존 DB에는 `done_at` 컬럼이 이미 생겼을 수 있음. SQLite라 남아 있어도 무해(코드가 안 씀). 지우지 않음.
- 미확인: 브라우저 렌더. NAS 재빌드 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

---
# 이전 기록

## 최신 작업 (질문함 보관함 + 날짜시간, 2026-12-06)
- 한 줄: 질문함(`/questions`)에 접이식 "보관함"을 추가. 답변 완료·에스컬레이션된 질문을 답변 내용, 답변 시각과 함께 쌓아 보여줌. 열린 질문은 위에 그대로.
- 날짜시간(KST `MM-DD HH:MM`, 기존 `kst` 필터): 개인·회사 목록 카드, 작업 상세(작성·수정), 질문함(질문·답변 시각).
- DB 변경 없음: `questions` 테이블이 이미 `answer`, `answered_at`을 저장함. `ui.questions_page`가 `archive`(answered+escalated)를 템플릿에 넘김.
- 바뀐 파일: `synology/app/{ui.py,icons.py}`(아이콘 `message-square`), `templates/{questions,lane,task}.html`, `tests/test_questions.py`(테스트 2개 추가).
- 결정: 보관함은 접힘이 기본, 답변 시각 최신순, 페이지 나누기 없음(추정: 양이 적음). 질문 날짜 연도는 표시하지 않음(기존 형식 유지).
- 미확인: 브라우저 렌더. 전체 테스트 결과는 아래 최종 보고 참조.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_questions.py`.
- 충돌 해소(2026-12-06): PR #32 브랜치에 main(#31 report_event)을 병합. 충돌은 README_CLAUDE.md뿐, 두 기록 모두 유지. 코드 충돌 없음. 병합 후 `icons.py`는 두 쪽 아이콘 모두 유지됨.

## 이전 작업 (루시 행동 기록: report_event + 문서함, 2026-12-06)
- 한 줄: MCP 도구 `report_event(kind,result,task_id?,repo?,pr?,note?)` 추가. 호출하면 텔레그램 한 줄 + `events` 테이블 기록. `/events`(문서함, 헤더 scroll-text 아이콘)에서 날짜별로 보고 `?task=<id>`로 작업별 필터.
- kind: pr_merged, pr_closed, deploy, ci, task_closed, question_answered, plan_approved, priority_work, cloudflare, gbrain, repo, save, routine_failed, other. result: ok/fail/skipped/info. 두 레인 토큰(루시)만 허용, 라라·모토코 403, `READ_TOOLS`에 없음(읽기 OAuth 토큰 불가). 메모는 500자, 비밀 치환(`tachikoma._scrub`).
- 자동 기록: `report_result`(텔레그램도 보냄), `answer_question`, `approve_plan`은 텔레그램+기록. `update_task`로 status가 바뀌면 기록만(텔레그램 없음). 기록 쓰기 실패는 도구 호출을 깨지 않음(`report_event`만 500).
- 바뀐 파일: `synology/app/{events.py(새),mcp.py,ui.py,icons.py,schema.sql}`, `templates/{events,base}.html`(events 새), `tests/test_events.py`(새), `tests/test_oauth.py`(도구 수 11→12). 새 env 없음. NAS 재빌드 필요(새 테이블 `IF NOT EXISTS`).
- 결정: "문서함" 화면이 코드에 없어서 `/events`를 새로 만들어 문서함으로 둠(추정). report_result/answer_question이 원래 텔레그램을 보내지 않았음(코드 확인) → 이번에 추가.
- 안 한 것: 루틴 프롬프트 갱신(루시 담당). 루틴 실패 감지는 별도 검토 — `events.last_reported_at()`만 준비, 알림 로직 없음. UI 브라우저 렌더 미확인.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_events.py`.
- 충돌 해소(2026-12-06): PR #30 브랜치에 main(#29)을 병합. 충돌은 README_CLAUDE.md뿐, 두 기록 모두 유지. 코드 충돌 없음.

---
# 이전 기록

## 최신 작업 (라라에게 첨부 이미지 base64로 전달, 2026-12-06)
- 증상: 라라가 서명 URL을 받으려 하면 Cloudflare Access 302 로그인 페이지가 와서 이미지를 못 봄(작업 20261206-002403-952306).
- 고침: `hook`으로 보내는 payload의 prompt에 이미지를 base64 코드블록으로 직접 넣음(`attachments.prompt_section(task_id, inline=True)`). `/tmp/fixer-refs/<task_id>/`에 `base64 -d`로 풀어 보라는 안내 포함. 총 1 MiB(원본 바이트) 초과분은 기존 서명 URL로 남김.
- DB의 `sent_prompt`에는 URL 버전만 저장(base64로 DB·웹이 부풀지 않게). `send_personal`, `send_follow_up` 둘 다 적용.
- 새 env(optional): `FIXER_ATTACHMENT_INLINE_MAX_BYTES`(기본 1048576, 0이면 끔). `.env.example`에 추가.
- Cloudflare Access 설정은 건드리지 않음(변경이 필요하면 용진 OK 후에만). 토큰·인증·compose·Dockerfile 변경 없음.
- 바뀐 파일: `synology/app/{attachments,tachikoma,config}.py`, `synology/.env.example`, `tests/test_attachments.py`(테스트 2개 추가).
- 미확인: claude-hook이 큰 prompt(수백 KB)를 받는지, 러너가 prompt를 argv로 넘기면 길이 한도(약 128KB)에 걸릴 수 있음(추정). 실제 라라 작업으로 확인 필요. 안 되면 예산을 줄이거나 hook 작업 파일 방식 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_attachments.py`.

---
# 이전 기록

## 최신 작업 (개인·회사 목록 정리 + 새 작업 저장 버튼, 2026-12-06)
- 한 줄: 목록 섹션을 `<details class="sec">`로 접을 수 있게 하고, 상태를 흐름 순서로 재정의. 새 작업 화면의 저장 버튼을 우상단(제목 줄)으로 옮김.
- 섹션(`ui.SECTIONS`: key, 라벨, Lucide 아이콘, 상태들, 기본 열림): 인박스(new, 열림·항상 표시) / 답변 대기(needs_answer, 열림) / 준비·승인(prep, approved, 열림) / 진행 중(queued, running, 열림) / 보류(held, 접힘) / 완료·종료(done, failed, escalated, closed, 접힘) / 보관(archived, 접힘) / 기타(나머지, 접힘). 빈 섹션은 인박스 외 숨김. 예전엔 queued·running·done 등이 모두 "기타"였음.
- 저장 버튼: `<button form="newtask">`를 `.pagehead`에 둠(폼 밖, `form` 속성으로 연결). 아래쪽 버튼은 삭제.
- 바뀐 파일: `synology/app/{ui.py,icons.py}`, `templates/{lane,new,base}.html`, `tests/test_gtasks_import.py`(보관 테스트 수정 + 새 테스트 1개). 새 아이콘 5개(list-checks, play, pause, check, ellipsis).
- 미확인: 실제 브라우저 렌더, 접힘 상태 기억(저장 안 함, 새로고침하면 기본값).
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_gtasks_import.py`.

---
# 이전 기록

## 최신 작업 (Fixer 헤더 레이아웃, 2026-12-06)
- 한 줄: 헤더에서 "홈" 링크 삭제, `FIXER` 글씨를 `/` 링크(홈 버튼)로 바꿈. 개인·회사·질문함은 Lucide 아이콘만 남김(`aria-label`+`title`로 이름 유지).
- 바뀐 파일: `synology/app/templates/base.html`(헤더 마크업 + `header a.brand` CSS), `tests/test_flow.py`(테스트 1개 추가).
- 결정: 참고 이미지 다운로드가 302(로그인 HTML)로 실패해 못 봄. 요청 글만 보고 구현(추정). 아이콘은 기존 `user`, `building-2`, `circle-help` 그대로.
- 미확인: 실제 브라우저 렌더(간격·정렬).
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4 tests/test_flow.py -k header`.

---
# 이전 기록

## 최신 작업 (GBrain 에이전트 카드 타임아웃 수정, 2026-12-06)
- 한 줄: `/api/agents` 타임아웃 4초→15초, 실패(타임아웃·HTTP 오류·네트워크·파싱·빈 목록)는 캐시하지 않고 다음 홈 로드에서 재시도, 실패 시 홈에 "GBrain 에이전트 목록을 불러오지 못해 기본 카드를 보여요." 한 줄 + 내장 4카드.
- 원인(요청서 기준): 10여 개 토큰의 프로필 요약 읽기가 4초를 넘김 → `None`을 30초 캐시 → 4카드 고정. 토큰·Cloudflare 설정은 건드리지 않음.
- 바뀐 것: `app/flow.py`(`GBRAIN_TIMEOUT=15.0`, `_gbrain_list`가 `(목록, 실패여부)` 반환, 성공만 30초 캐시, `state()["agents_error"]`), `app/templates/home.html`(실패 때만 오류 줄, `role="status"`), `app/icons.py`(Lucide `triangle-alert` 추가), `tests/test_flow.py`(테스트 6개 추가).
- 결정: GBrain 미설정이면 오류 줄 없음(실패가 아님). 빈 목록·이름 없는 항목도 실패로 봄. 업데이트 버튼 없음. 새 env 키 없음, `.env.example` 변경 없음.
- 테스트: `env -u PYTHONPATH python3 -m pytest -q -n 4` → 240 passed. (xdist 없이는 매우 느림; 기존 테스트가 원래 느림.)
- 재현: `FIXER_GBRAIN_URL`을 응답 느린 서버로 두고 홈 `/` 열기 → 오류 줄 + 4카드, 다음 로드에 다시 호출.
- 미확인: 실제 GBrain 응답 시간(15초 안에 끝나는지), 브라우저 렌더. 홈 요청은 최악 15초 대기 가능(추정).
- NAS 재빌드 필요. 기존 GBrain URL·토큰 변경 불필요. push/PR은 runner가 함.

---
# 이전 기록

## 이전 작업 (Lucy 작업 종료 웹훅 + 에이전트 카드 + 작업 흐름 애니메이션, 2026-12-05)
- 기준: `main` e098794 (PR #23). NAS 재빌드 필요(앱 코드 + DB 마이그레이션: 새 테이블 3개, `IF NOT EXISTS`).
- 새 env(모두 optional): `FIXER_LUCY_WEBHOOK_URL`(plain), `FIXER_LUCY_WEBHOOK_SECRET`(secret), `FIXER_GBRAIN_AGENTS_TOKEN`(secret). `FIXER_GBRAIN_URL`은 이제 `GET /api/agents`에 쓰임. `FIXER_GBRAIN_TOKEN`은 그대로 미사용(이 작업에서 보내지 않음). 실제 `.env`에 넣고 컨테이너 재생성은 사람이 함.
- 웹훅 `app/lucy_webhook.py`: `scheduler.apply_job`이 `_apply_job` 뒤에 호출. done/failed/timeout/cancelled/questions에서 1회 POST(한도 대기는 제외). 본문 `{event:"job_ended",task_id,title,lane,job_id,status,pr_url,summary(1500자, 비밀 치환),questions:[{id,text}]}`. `status`=적용 후 작업 상태. 둘 다 비면 꺼짐, 하나만 있으면 경고 1줄 + 꺼짐. `webhook_posts(job_id PK)`로 중복 방지(POST 전에 선점, 실패해도 재시도 안 함). 타임아웃 5초, 리다이렉트 안 따름, 예외는 타입 이름만 로그.
- 홈 카드: `app/flow.py`. GBrain 목록(짧은 타임아웃, 30초 캐시) 또는 내장 목록(루시, 라라, 모토코, 타치코마). 활성 = 실행 중 작업(라라=personal, 모토코=company) 또는 `agent_seen` 10분 이내. `auth.agent_lanes`가 세 토큰 성공 호출마다 `agent_seen` 갱신(OAuth 토큰은 이름 없음). `scheduler.tick` 시작 시 타치코마 갱신. 마지막 접속 = GBrain `last_used`(별도 표시).
- 사용량: 라라 = `usage.latest()` 5시간 창. 루시 = 새 MCP `report_usage(agent,percent_used,plan_note)`(두 레인 토큰만, 라라·모토코 403, `READ_TOOLS`에 없음) → `agent_usage` 테이블. 모토코 샘플 없으면 `러너 연결 전`. 같은 스키마(percent, reset, note, recorded_at, text).
- 흐름: `app/flowsvg.py`가 넓은/좁은 두 SVG 생성(글래스 패널, 곡선, SMIL 점, 민트 signpost). `GET /flow.json`(UI 라우터, 토큰 없음, `/{lane}`보다 앞)을 15초마다 폴링해 글로우·카드 갱신. 글로우: 실행 중 → 라라+hook, 열린 질문 → 질문함, `escalated`/`[확인]` → 확인+너, 최근 tick → 타치코마. `prefers-reduced-motion`이면 점 숨김, 펄스 없음.
- 바뀐 파일: `app/{lucy_webhook,flow,flowsvg}.py`(새), `app/{scheduler,auth,mcp,db,ui,config,icons}.py`, `app/schema.sql`, `app/templates/{base,home}.html`, `.env.example`, `tests/test_flow.py`(새), `tests/test_oauth.py`(도구 수 9→10).
- 미확인: 실제 브라우저 렌더(스크린샷 못 봄). 곡선·좌표는 눈으로 확인 안 됨. 실제 GBrain `/api/agents` 응답 모양(추정: 목록 또는 `{agents:[{name,profile_summary,last_used}]}`).
- 다음 단계: 브라우저에서 SVG 배치 확인, Lucy가 `report_usage`를 주기적으로 호출하게 설정, 웹훅 수신 쪽 구현.
- 확인: 전체 `env -u PYTHONPATH python3 -m pytest -q` 220 통과(약 4분). 옛 테스트 2개 갱신(홈에 타치코마 카드, 홈 스크립트 1개 추가).
- 재현: `env -u PYTHONPATH python3 -m pytest -q tests/test_flow.py`.


## 이번 작업 (작업 이미지 첨부, 2026-12-05)
- 기준: `main` e098794 (PR #23). 새 모듈 `synology/app/attachments.py`. 새 테이블 `attachments`(schema.sql, IF NOT EXISTS, `init_db`가 옛 DB에도 만듦). NAS 재빌드 필요. 볼륨·compose·Dockerfile 변경 없음.
- 저장: `{FIXER_DATA_DIR}/attachments/<task_id>/<첨부id><.jpg|.png|.webp|.gif>`. 원래 파일명은 DB에만. 종류는 매직 바이트로 판별, 확장자가 다르면 거부(없으면 허용). 기본 10 MiB / 작업당 10개. 바이트는 그대로 저장(리사이즈·메타 제거 없음, 새 의존성 없음; python-multipart는 이미 있었음).
- 웹: 새 작업 폼과 상세에 파일 선택·붙여넣기·끌어놓기(바닐라 JS). 새 작업은 파일을 모두 검증한 뒤에만 `create_task`(실패하면 작업 없음, 저장 중 실패 시 `discard_task`). 상세: `POST .../attachments`(추가), `POST .../attachments/{id}/delete`, `GET .../attachments/{id}`(UI 경로, 레인·작업 소속 확인, 서명 URL 없음). 아이콘 `image`, `image-plus`, `trash-2` 추가.
- API: `GET /api/attachments/{id}`는 별도 라우터(`api.file_router`, 전역 bearer 없음). `exp`/`sig`가 있으면 서명만 검사, 없으면 레인 bearer(Lara→회사 403). 서명 = hex(HMAC-SHA256(key, "<id>.<exp>")). 키: `FIXER_ATTACHMENT_SIGN_SECRET`, 비면 `{data}/attachment_sign.key`(없으면 무작위 생성, 0600). `logging_setup`이 `sig=` 값을 `***`로 가림.
- MCP: `create_task`/`update_task`에 `attachments[{filename,data(base64)}]`, `update_task`에 `remove_attachment_ids`. `get_task`는 `attachments` 목록(+새 서명 `url`, 바이트 없음). 새 도구 `get_attachment`(image 콘텐츠), `oauth.READ_TOOLS`에 추가. 도구 수: 요구서 기준 9→10, 리베이스한 main(#24)에 `report_usage`가 이미 있어 실제 11(test_oauth 두 곳 11로 맞춤). update는 모두 검증한 뒤에 쓰기, 개수 한도는 삭제 후 기준.
- Tachikoma: `build_prompt`와 `send_follow_up`이 `finalize` 뒤에 `attachments.refresh_prompt`로 `## 참고 이미지`(파일명 + 서명 URL + curl /tmp/fixer-refs/<task_id>/ + 커밋 금지 안내)를 매번 새로 붙임. 옛 섹션은 지움. 첨부가 없으면 섹션 없음. `sent_prompt`에 저장되므로 서명 URL이 DB와 웹 "보낸 지시서"에 남음(24시간 후 만료; 추정: 허용 가능).
- env(선택, 모두 비워도 동작): `FIXER_ATTACHMENT_MAX_BYTES`, `_MAX_COUNT`, `_TTL_SECONDS`, `FIXER_ATTACHMENT_SIGN_SECRET`(비밀). 라이브 `.env`는 안 건드림. 기본값·키 파일이면 `.env` 변경 불필요.
- 시험: 새 `tests/test_attachments.py` 14개. 전체 결과는 PR 보고 참고.
- 결정: 기본 공개 URL은 `FIXER_PUBLIC_BASE_URL`, 비면 `https://fixer.effortlesslab.com`. 회사 작업 첨부는 저장·조회만 가능, 회사 훅은 여전히 스텁.
- 미확인: 실제 브라우저 확인(붙여넣기/끌어놓기 JS), 실제 Lara가 curl로 받는지, CI 결과. 형제 작업 70c51833…과의 충돌은 이 브랜치에서 `lucy_webhook.py` 등을 안 건드려서 없을 것으로 추정.
- 재현: `env -u PYTHONPATH pytest -q tests/test_attachments.py`

---
## 이전 작업 (Lara 질문함 + Lucy 후속 작업 + 디스패치 자격 강화, 2026-12-05)
- 기준: `main` 9e97d61 (PR #20) 위. 새 env 키 없음. NAS 재빌드 필요(앱 코드 + DB 마이그레이션).
- 자격(`db.is_eligible`): 규칙은 이미 맞았음(approved, 또는 new+triage now). 고친 곳은 `_restore_status`: `resume_status`가 approved일 때만 approved, 아니면 triage now일 때만 new, 그 외 held(triage prep이면 prep). 실패한 전송·한도 대기 후 빈 triage/later 작업이 eligible로 돌아가던 구멍을 막음. `send_personal`도 맨 앞에서 `is_eligible`을 다시 확인. 다른 전송 경로는 없음(`claim_task`가 모든 경로에서 `is_eligible` 확인).
- `## 질문`: `spec_template.md` 끝에 고정 섹션 + Standard rules에 "막힌 결정은 추측하지 말고 질문 후 멈춤, 없으면 `none`". `spec_prompt.ensure_questions_section`/`finalize`(= save 보장 후 질문 보장)를 `build_spec`, `tachikoma.build_prompt`, 후속 프롬프트에 적용. 원본 `prompt` 필드는 안 바꿈.
- 파서 `synology/app/questions.py` `parse_questions`: `## 질문` 본문을 번호/불릿으로, 없으면 빈 줄로 나눔. `none`/`없음`/`n/a`/`no questions`은 빈 목록. 템플릿 안내 문장은 무시.
- 작업 종료(`scheduler.apply_job`): done/failed/timeout/cancelled에서 500자 자르기 전 전체 문자열 필드(summary, error, result, report, output, message)를 파싱. 한도 대기에서는 파싱 안 함. 질문이 있으면 `questions` 행(open) 저장 + 작업 `needs_answer`(+ pr_url, result_note, `job_branch`, `job_result`). 없으면 기존 done/failed/재시도 그대로. `needs_answer`는 `apply_poll`의 종료 상태이고 `list_pollable`에서 제외.
- DB: 테이블 `questions`(schema.sql, IF NOT EXISTS), `tasks.job_branch`·`job_result` 컬럼, 상태 `needs_answer`. 옛 DB는 `init_db`가 `tasks`를 복사-삭제-이름변경으로 재생성(행 보존, CHECK 갱신). `opinions` 테이블은 그대로, 쓰지 않음.
- MCP: `list_questions`(읽기 전용 토큰 가능, `oauth.READ_TOOLS`에 추가), `answer_question(id, answer, action)`: `close`(답 저장, 작업 종료 상태 정리: 훅 성공이면 done, 아니면 failed), `escalate`(personal `[확인]` 작업 생성, triage later → held, 전송 불가), `follow_up`(`tachikoma.send_follow_up`: 같은 작업·같은 브랜치로 새 훅 job, `base`=저장된 `job_branch`, 모르면 작업의 base/main을 보내고 프롬프트에 "브랜치 모름" 적음. 새 작업·새 PR 없음, FIXER_DISPATCH와 무관한 직접 전송). 전송 실패 시 질문은 open 유지(502). 다른 질문이 남아 있으면 작업은 `needs_answer`.
- 웹: 헤더 `질문함`(Lucide `circle-help` 추가) → `/questions`(열린 질문 최신순, 작업 링크, PR, KST). 목록에 `답변 대기` 섹션. 웹 답변 폼 없음. HTTP API 라우트는 추가 안 함(MCP만).
- 시험: 새 `tests/test_questions.py` 25개. `tests/test_oauth.py` 도구 수 7→9. 전체 `env -u PYTHONPATH python3 -m pytest -q` → 198 passed. `test_no_forbidden_perm_commands` 통과.
- 결정: 마지막 열린 질문을 `escalate`해도 작업은 close와 같이 정리(훅 성공이면 done). 후속 job이 한도/재시도로 끝나고 열린 질문이 없으면 `failed`.
- 미확인: 실제 훅이 `branch` 필드를 job JSON/202에 주는지(요구서 기준 추정), 실제 훅이 후속 `base`로 기존 PR 브랜치를 이어서 쓰는지, GitHub Actions 결과. 실제 브라우저 확인 안 함.
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && env -u PYTHONPATH v/bin/pytest -q tests/test_questions.py`
- 정리: 200줄 제한 때문에 오래된 작업 기록(2026-12-04 이전 및 일부 12-05)을 지움. 내용은 git 기록에 있음.

---
## 이번 작업 (main 병합 충돌 해결, PR #21 이후, 2026-12-05)
- 충돌 파일: `README_CLAUDE.md`만(내용 충돌). `synology/app/templates/task.html`은 자동 병합됨: #21 배지 클래스 `s-{{ task.status }}`와 #20 필드(`prompt`, `timeout_min`, `base`, 읽기 전용 `sent_prompt`) 둘 다 있음. `base.html`·`lane.html`은 main(#21) 그대로.
- 해결: `origin/main`을 병합 커밋으로 합침(force push 없음). README는 양쪽 항목 모두 유지.
- 전체 시험 결과: `env -u PYTHONPATH python3 -m pytest -q` → 172 passed (이전 head와 같은 수). `test_no_forbidden_perm_commands` 통과. push·CI 결과는 미확인(runner가 push).

---
## 이번 작업 (CI 오탐 수정: 금지 명령어 문자열 검사, 2026-12-05)
- 원인: `test_no_forbidden_perm_commands`가 추적 파일 전체에서 금지 토큰 두 개를 글자 그대로 찾음. `spec_template.md`와 `tests/test_spec_prompt.py`의 금지 문구가 걸림(오탐, 실제 실행 코드 없음).
- 한 일: 두 파일의 문구를 "파일 권한 비트를 바꾸지 말 것 / 권한·소유자 변경 셸 명령을 쓰지 말 것"으로 바꿈. 토큰 없음. `test_no_prompt_fills_template`은 새 문구 `Do not change file permission bits`를 계속 확인함. `test_no_forbidden_perm_commands`는 안 건드림.
- 전체 트리 검색: `tests/test_fixer.py`의 분리 문자열 외 히트 없음.
- 전체 시험: `env -u PYTHONPATH python3 -m pytest -q` → 172 passed (CI와 같은 수).
- 남은 일: PR #20은 열어 둠. 다른 에이전트가 CI 확인 후 병합.
- 참고: 이 파일이 200줄을 넘음(오래된 기록). 정리는 사람이 정할 일.

---
## 이번 작업 (Tachikoma 작업 지시서 + /save 보장, 2026-12-05)
- 한 일: `spec_template.md`(루시 템플릿 + Standard rules + Save 섹션)와 `spec_prompt.py` 추가. `tachikoma.build_prompt`가 매 전송(한도 대기 후 재전송 포함)마다 사용. `prompt`가 있으면 그대로(LLM 없음), 없으면 템플릿 채움(title=목표, body=Context/요구/체크, repo·base), 그 뒤 `ensure_save_section`(멱등: 제목 또는 `/save`+`README_CLAUDE.md`가 있으면 추가 안 함). 원본 `prompt` 필드는 안 바꿈.
- 선택 LLM 확장: `FIXER_SPEC_LLM_URL`(비면 꺼짐). 채운 템플릿에만 적용. 실패(타임아웃/500/잘못된 JSON/빈 응답)면 채운 템플릿으로 전송, 로그엔 예외 타입만. KEY는 SECRET_KEYS. MODEL 비면 `model` 필드 생략.
- DB: `timeout_min`, `base`, `sent_prompt` 컬럼(`NEW_COLUMNS`로 시작 시 추가). `sent_prompt`는 POST 직전에 저장(전체 길이), 재전송 때 재사용. title/body/repo/prompt/base를 고치면 비움(결정: 오래된 지시서 방지).
- 훅 페이로드: `timeout_min`(작업값 또는 `FIXER_HOOK_TIMEOUT_MIN`, 기본 45, 10~120 검증), `base`(기본 main). `mode: write`는 안 넣음. `create_pr`, `thread`, 인증, UA 그대로.
- API/MCP/웹폼에 `prompt`, `timeout_min`, `base` 노출. 작업 상세에 읽기 전용 `보낸 지시서`(Lucide `send` 아이콘 추가). 업데이트 버튼 없음.
- 결과 경로(`apply_job`→`apply_poll`→`_write_result`)는 이미 `pr_url`, `result_note`(500자), `status`를 저장함. 틈 없음, 테스트만 추가. 길이 제한은 앱에 없음(30KB 시험 통과).
- 테스트: 새 `tests/test_spec_prompt.py` 31개. 전체: `env -u PYTHONPATH pytest -q` → 172 passed(이전 141). 기존 `test_prompt_field_wins`는 `/save` 덧붙임에 맞게 고침.
- 소유자 할 일: NAS 재빌드 필요(앱 코드 변경). `.env` 변경은 선택(`FIXER_HOOK_TIMEOUT_MIN`, `FIXER_SPEC_LLM_*`). 실제 전송은 여전히 `FIXER_DISPATCH=1`과 `FIXER_HOOK_SECRET` 필요.
- 미확인: GitHub Actions(pytest, docker-build) 결과(이 박스에서 못 봄), 실제 FreeLLMAPI 응답 형식(가짜 서버로만 시험), 실제 훅이 `base`/`timeout_min`을 받는지(요구서 기준 추정).
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && env -u PYTHONPATH v/bin/pytest -q tests/test_spec_prompt.py`

---

## 이번 작업 (Fixer UI 디자인 정리, 2026-12-05)
- 한 일: 웹 UI를 다듬음. 디자인 시안 파일은 저장소에 없어서(요청에 첨부 없음) 직접 정함: CSS 변수 기반 라이트/다크(`prefers-color-scheme`), 고정 헤더 + 알약형 내비, 둥근 카드(hover), 상태 배지 색(`s-running/approved/done/failed/escalated`), 포커스 링, 홈 큰 버튼(아이콘 위). 아이콘은 기존 Lucide 인라인 SVG(`icons.py`) 그대로, 새 아이콘 없음.
- 앱 안 "업데이트" 버튼 없음. 코드는 `synology/app/` 안에서만 변경. 동작·라우트·DB 변경 없음.
- 바뀐 파일: `templates/base.html`(CSS 전체 교체), `templates/lane.html`·`task.html`(상태 배지 클래스).
- 미확인: 실제 브라우저 화면 확인은 못 함(헤드리스). 시안이 따로 있으면 알려 주세요.

## 이전 작업 (Lara 훅 구독 사용량 감시 + 텔레그램 임계값 알림, 2026-12-05)

---
## 이전 작업 (Lara 훅 구독 사용량 감시 + 텔레그램 임계값 알림, 2026-12-05)
- 한 일: 기존 훅 job JSON의 `quota` 객체(`scheduler.fetch_job`이 이미 읽음)에서 사용량을 읽어 SQLite에 저장하고, 임계값을 넘으면 `telegram.send(text, alert_key)`로 알린다. **새 자격증명 없음**, 새 훅 엔드포인트 없음, 훅 POST 페이로드 변경 없음. Grok·Motoko 사용량은 이 작업에 **없음**(Grok Bot 사용량은 나중에 Lucy가 기록).
- 새 모듈 `synology/app/usage.py`: `parse`(utilization = 사용 비율 0~1, 퍼센트 = ×100), `record`(10분 내 같은 값이면 건너뜀, 60일 지난 행 삭제), `baseline`(24시간 이상 지난 같은 창 샘플 중 utilization>0의 중앙값, 4개 미만이면 없음), `decide`, `observe`(절대 raise 안 함), `view`, `report_lines`. HTTP 없음.
- 테이블 `usage_samples`(schema.sql, `CREATE IF NOT EXISTS`): 시각, job_id, five/seven util·resets_at. 비밀·프롬프트·메일 저장 안 함.
- 알림 키: `usage:seven_day:pct`(주간 사용률 ≥ `FIXER_USAGE_ALERT_PCT`, 첫 샘플부터 동작), `usage:seven_day:ratio`, `usage:five_hour:ratio`(현재 ≥ `FIXER_USAGE_ALERT_RATIO` × 기준값, 기준값 ≥ 0.05, 샘플 ≥ 4). 하루 1회 중복 방지는 기존 telegram 규칙 그대로. 텔레그램이 꺼져도 샘플은 저장.
- 관찰 위치: `scheduler.poll_once`가 job GET 200 + quota를 받을 때마다 `usage.observe`(상태가 wait여도). `scheduler.tick`에서 그 tick에 관찰이 없으면 `observe_idle`이 `db.latest_personal_job_id()`(done/failed 포함)를 GET해서 quota만 읽음(task 변경 없음). job id가 없으면 아무것도 안 함. 스케줄러가 꺼져 있으면 폴링 없음.
- CLI `fixer usage`: 저장된 최신 샘플, 임계값, 각 알림의 would fire/quiet 출력. 네트워크·텔레그램 호출 없음. 샘플 없으면 `usage: no sample yet`, 종료 0. 설정이 잘못되면 `fixer check` 출력과 종료 1.
- 웹: `/personal`에만 읽기 전용 한 줄(Lucide `gauge`, 5시간·7일 %와 KST 리셋). `/company`에는 없음. 버튼 없음.
- `.env.example`: `FIXER_USAGE_ALERT_PCT`/`_RATIO` 주석만 바꿈(`optional` 포함, "unused in code" 삭제). 값 80, 2 그대로. Dockerfile/compose 변경 없음(재빌드 불필요). Cloudflare Access 변경 없음. 새 env 키 없음(기본 80/2).
- 테스트: 새 `tests/test_usage.py` 12개. `env -u PYTHONPATH python3 -m pytest -q` → 141 passed(이전 129).
- 소유자 할 일: 다른 임계값을 원하면 라이브 NAS `.env`의 `FIXER_USAGE_ALERT_PCT`/`_RATIO`를 고치고 컨테이너 재생성. 텔레그램 키는 이미 `.env`에 있음(채팅에 붙이지 말 것).
- 미확인: GitHub Actions(pytest, docker-build) 결과(이 박스에서 못 봄), 실제 훅 quota가 오래된 job에서도 최신 값인지(추정: 계정 단위라 최신일 것), 깨끗한 새 venv 설치 실행은 안 함(현재 환경 python3 -m pytest로 실행).
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && env -u PYTHONPATH v/bin/pytest -q tests/test_usage.py`

---

## 현재 상태
- 루트에서 `python3 -m pytest -q`: 31 passed (기존 16 + 신규 15).
- `fixer serve` 실제 기동: /health 200, /personal 200, fixer.db 생성 확인.
- docker가 없어 이미지 빌드는 실행 못함 (미확인).

## 결정
- Lucy 토큰 없이 웹 UI는 로그인 없음(Cloudflare Access 예정).
- Lucide는 CDN 스크립트 대신 인라인 SVG로 포함(네트워크 불필요). 경로 데이터는 기억에 의존해 옮김 (추정: 공식 파일과 대조 필요).
- GET /api/tasks/{id}는 있는 id가 다른 lane이면 403, 없으면 404.
- 승인 버튼 라벨: "기획서 승인".

## 다음 단계
- MCP, 스케줄러/디스패치, 구글 태스크 가져오기, 텔레그램, 의견 중계, GBrain, PWA는 미착수.
- NAS 배포는 YongJin이 `synology/`를 복사해 compose 실행 (.env에 DATA_HOST_DIR, 토큰 설정).
- NAS의 app-data 폴더 쓰기 권한은 미확인. 권한 변경 명령은 쓰지 않음.

## 재현
    pip install -e "synology[dev]" && python3 -m pytest -q
    cd synology && FIXER_DATA_DIR=/tmp/fx python -m app serve   # http://127.0.0.1:8830

---
# 이전 작업 기록

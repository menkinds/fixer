# README_CLAUDE (/save)

## 최신 작업 (에이전트 카드를 화면 가운데 모달로, 2026-12-07)
- 한 일: 도표 에이전트 노드를 누르면 카드가 화면 정중앙 팝업(`#agent-modal` > `#agent-dialog`, `position:fixed`, flex 중앙)으로 뜸. 도표 위 인라인 패널(`#agent-panel`)은 없앴고 자리도 안 남김(모달은 도표 뒤 DOM, 숨김일 땐 `display:none`).
- 닫기: X 버튼(Lucide `x`), 배경 클릭, Esc. 닫으면 눌렀던 노드로 포커스 복귀. 열려 있는 동안 `body{overflow:hidden}`로 뒤 스크롤 막음, 배경 어둡게(rgba .62), Tab은 X 버튼에 고정(간단한 포커스 가둠).
- 크기: `width:min(420px, 100vw - 32px)`, `max-height:100dvh - 32px`, 넘치면 팝업 안에서 스크롤. `role="dialog" aria-modal="true"`, aria-label은 열 때 "<이름> 에이전트 카드"로 설정.
- 카드 내용·폴링 갱신은 그대로(카드는 모달 안에 있고 하나만 보임). 같은 노드 다시 누르기로 닫는 동작은 없어짐(배경이 가려서 누를 수 없음). 18e90090(Esc 닫기) 포함.
- 바뀐 파일: `synology/app/templates/{home,base}.html`, `tests/test_flow.py`.
- 확인: 모달 마크업·인라인 패널 없음·스크립트 문자열 테스트 갱신. 실제 브라우저 400px/데스크톱 확인은 못 함(이 환경 크롬에 libglib 없음) → 배포 후 눈 확인 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

## 질문
- 카드의 '레인 배지': 실제 에이전트 카드는 활성/대기 배지만 있고 개인/회사 배지는 stub 카드에만 있음. '내용 그대로' 요구에 따라 바꾸지 않음.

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

## 질문
none

---
# 이전 기록

## 최신 작업 (목록 100개씩 쪽 나누기, 2026-12-06)
- 한 일: 문서함·레인 목록(섹션별)·질문함(열린/보관)을 한 쪽 100개로 나눔. 서버가 SQL `LIMIT/OFFSET`으로 자름(전부 읽고 브라우저에서 자르지 않음). 무한 스크롤은 원래 없었음(문서함은 300개 상한이었음 → 쪽 나누기로 대체).
- 화면: 이전/다음 버튼(Lucide `chevron-left`/`chevron-right` 인라인 SVG, 44px 터치 영역)과 `현재 / 전체` 글자. 쪽이 2개 이상일 때만 보임. 400px에서도 가운데 한 줄.
- URL: 문서함 `?page=N`. 질문함 열린 목록 `?page=N`, 보관함 `?page_archive=N`. 레인 목록은 섹션이 여러 개라서 섹션마다 `?page_<섹션키>=N`(내 판단: 한 `page`로 여러 섹션을 같이 넘기면 쪽 수가 달라 혼란). 키: inbox, answer, ready, active, held, finished, archived, other. 쪽 번호가 있는 섹션은 열린 채로 보임.
- 필터·검색: 우선순위 탭(`p`)과 문서함 작업 필터(`task`)는 SQL 조건. 탭·필터 링크는 쪽 값을 버려서 1쪽으로 감. 쪽 링크는 다른 쿼리 값을 유지. 잘못된 값(글자, 0, 음수)은 1쪽, 끝 넘는 값은 마지막 쪽.
- 바뀐 파일: `synology/app/{paging(새),db,events,ui,icons}.py`, `templates/{_pager(새),events,lane,questions,base}.html`, `tests/test_paging.py`(새).
- 검색창은 앱에 없음(필터는 우선순위 탭·작업 필터만).
- 확인: tests/test_paging.py 통과(101개 → 2쪽, 경계 100/101/200, 잘못된 쪽 값, 필터+쪽). 전체 pytest 315개 통과. 실제 브라우저 400px 렌더는 못 봄(CSS·HTML 문자열만 테스트). 새 env 없음, 재빌드 필요.
- 남은 일: NAS 배포 후 400px/데스크톱 눈 확인. MCP `list_tasks`/`list_questions`와 `/api` 목록은 그대로(전부 반환) — 필요하면 따로 쪽 나누기.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

## 질문
none

---
# 이전 기록

## 최신 작업 (홈 에이전트 카드 숨김 + 도표 노드로 열기, 2026-12-06)
- 한 일: 홈(`/`)의 에이전트 섹션(`#agent-panel`)을 기본 숨김(`hidden`)으로 바꿈. 작업 흐름 도표에서 에이전트 노드(개인/회사 그룹의 모든 에이전트 + 루시 + 타치코마)를 누르면 도표 위에 그 에이전트 카드가 보임. 다른 노드 → 카드 교체, 같은 노드 다시 누르기 또는 닫기 버튼(Lucide `x`) → 숨김.
- 키보드: 노드는 `tabindex=0 role=button aria-expanded`, Enter/Space로 토글. 눌림 영역은 투명 `rect.hit`(폭 ≥ 48).
- 카드 연결: 카드 `data-ident`(= `flowsvg._ident(이름)`) ↔ 노드 `data-agent`. 타치코마 노드는 agent="tachikoma". 홈 카드가 없는 고정 에이전트(Codex·탈리아·키위·레베카·쿠사나기·바토)는 `flowsvg.stub_cards`로 간단 카드(`.gcard.stub`, 역할만) 생성. 폴링 스크립트는 stub을 무시(`:not(.stub)`).
- 분리 규칙: 도표·카드는 개인 메인(`/`)에만 있음. 회사 화면에는 없음(테스트).
- 바뀐 파일: `synology/app/{flowsvg,ui,icons}.py`(x 아이콘 추가), `templates/{home,base}.html`, `tests/test_flow.py`(새 테스트 4개, 카드/도표 순서 기대 반전).
- 확인: 전체 pytest 295개 중 293 통과 후 실패 2개(테스트 기대값 오류)를 고쳐 tests/test_flow.py 38개 통과(전체 재실행은 못 함). 실제 브라우저 클릭은 이 환경에 브라우저가 없어 못 봄(HTML 구조·스크립트 문자열만 테스트). NAS 배포 후 400px/데스크톱에서 눈으로 확인 필요(미확인). 새 env 없음, 재빌드 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

## 질문
none

---
# 이전 기록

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

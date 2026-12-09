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

## 세션 기록 — 2026-12-08에 옮김

- 옮긴 옛 기록: [[fixer-readme-archive-2026-12]] #2026-12

## 날짜별 구역 — 2026-12-08에 옮김

## 최신 작업 (홈 에이전트 카드 숨김 + 도표 노드로 열기, 2026-12-06)
- 한 일: 홈(`/`)의 에이전트 섹션(`#agent-panel`)을 기본 숨김(`hidden`)으로 바꿈. 작업 흐름 도표에서 에이전트 노드(개인/회사 그룹의 모든 에이전트 + 루시 + 타치코마)를 누르면 도표 위에 그 에이전트 카드가 보임. 다른 노드 → 카드 교체, 같은 노드 다시 누르기 또는 닫기 버튼(Lucide `x`) → 숨김.
- 키보드: 노드는 `tabindex=0 role=button aria-expanded`, Enter/Space로 토글. 눌림 영역은 투명 `rect.hit`(폭 ≥ 48).
- 카드 연결: 카드 `data-ident`(= `flowsvg._ident(이름)`) ↔ 노드 `data-agent`. 타치코마 노드는 agent="tachikoma". 홈 카드가 없는 고정 에이전트(Codex·탈리아·키위·레베카·쿠사나기·바토)는 `flowsvg.stub_cards`로 간단 카드(`.gcard.stub`, 역할만) 생성. 폴링 스크립트는 stub을 무시(`:not(.stub)`).
- 분리 규칙: 도표·카드는 개인 메인(`/`)에만 있음. 회사 화면에는 없음(테스트).
- 바뀐 파일: `synology/app/{flowsvg,ui,icons}.py`(x 아이콘 추가), `templates/{home,base}.html`, `tests/test_flow.py`(새 테스트 4개, 카드/도표 순서 기대 반전).
- 확인: 전체 pytest 295개 중 293 통과 후 실패 2개(테스트 기대값 오류)를 고쳐 tests/test_flow.py 38개 통과(전체 재실행은 못 함). 실제 브라우저 클릭은 이 환경에 브라우저가 없어 못 봄(HTML 구조·스크립트 문자열만 테스트). NAS 배포 후 400px/데스크톱에서 눈으로 확인 필요(미확인). 새 env 없음, 재빌드 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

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

## 세션 기록 — 2026-12-08에 옮김

- 옮긴 옛 기록: [[fixer-readme-archive-2026-12]] #2026-12

## 현재 상태 — 2026-12-08에 옮김

- 배포 연동(nas-runner): 양쪽 PR 머지됨(fixer #83, nas-runner #111). NAS에 .env 값을 넣기 전까지 꺼짐.

- 2026-12-07 (Hermes 구성·질문함·여러 저장소 작업): Hermes가 NAS에서 FIXER 질문의 1차 담당으로 동작함(웹훅 127.0.0.1:8644, routes fixer, 1+1 테스트 질문을 답하고 닫음 확인). 머지 완료·NAS 미반영: #71 루시 대신 답하기, #74 작업 하나에 여러 저장소(extra_repos, gbrain-nas 러너 #244 필요), #76 Hermes report_event 형식, #77 CI 자동 감지(ci_mode). 여러 저장소 작업은 자동 병합하지 않음.

- 2026-12-08 (질문 3단계·병합 버튼·nas-runner 연동 머지): 머지 완료·NAS 미반영 — #80 러너 재시작은 무료 재시도, #81 훅 400 이유 표시·프롬프트 2만 자 상한, #82 작업 화면 "확인하고 병합" 버튼, #84 needs_review 작업도 질문 생성(루시 → FIXER_LUCY_TIMEOUT_MIN 120분 뒤 용용), #83 nas-runner 실제 API 연동(+시간대 FIXER_NAS_RUNNER_UTC_OFFSET). nas-runner #111(/api/fixer/*)도 머지. parts #16 기본 CI 머지(테스트 2곳 수정), gbrain-nas #245 .env.example 설명.

## 날짜별 구역 — 2026-12-08에 옮김

## 최신 작업 (인박스 "대기중" 딱지, 2026-12-07)
- 한 일: 개인/회사 인박스 카드(`templates/lane.html`)에 `dispatch_status == 'waiting_repo'`(같은 저장소의 다른 작업·열린 PR 때문에 대기)이면 시계 아이콘 "대기중" 딱지(`data-waiting-repo`) 표시. 딱지에 마우스를 올리면 사유(dispatch_note).
- 바뀐 파일: `synology/app/templates/lane.html`, `tests/test_automerge.py`(새 테스트 1개).
- 확인: test_automerge 32개 통과. 전체 pytest 431개 통과(`-n 8`).
- 미확인: 실제 브라우저 렌더링. 한도 대기(waiting_limit) 딱지는 기존 그대로.

## 최신 작업 (토큰 사용추이 대시보드 `/usage`, 2026-12-07)
- 한 일: 헤더 chart-line 아이콘(라벨 "추이") → `/usage`. 이미 쌓이던 `usage_samples`(라라 5시간·주간 한도 %)를 기간(`?range=1|7|30`, 기본 7, 잘못된 값은 7)별로 서버에서 SVG 선 그래프로 그림. 현재값·리셋, 날짜별(KST) 최고치 표, 루시 자기 보고(`agent_usage`) 한 줄. 표본이 없으면 빈 안내(`data-empty`).
- 새 코드: `usage.series/chart_points/daily_peaks`, `ui.usage_page`, `templates/usage.html`, 아이콘 `chart-line`. DB·env·인증 변경 없음(다른 페이지처럼 UI 인증 그대로).
- 주의: 기존 테스트가 회사 페이지에 "사용량" 글자가 없어야 한다고 봄 → 헤더 라벨을 "추이"로 함.
- 확인: `tests/test_usage.py` 새 2개(페이지 기간 필터·표·빈 상태, 그래프 좌표 계산). 전체 pytest 426개 통과(`-n 8`).
- 미확인: 실제 브라우저 렌더링(이 환경에서 안 봄). 토큰 수 자체는 저장 안 함 — 한도 사용률만 있음(추정: 요청의 "토큰 사용추이"는 이것으로 충분).

## 2026-12-09 README에서 옮긴 러너 작업 기록 #2026-12
README_CLAUDE.md에 작업마다 붙던 '## 최신 작업' 구역과 '## 질문'을 글자 그대로 옮김.

## 최신 작업 (hallmark 디자인 적용, 2026-12-09)
- 조사(확인): hallmark = Nutlope/hallmark, AI 코딩 도구용 디자인 스킬(규칙 모음). 저장소에는 hallmark 언급이 없었음.
- 적용(`base.html` CSS만): 전역 `:focus-visible` 링(2px, 오프셋 2px), 버튼 `:active`·`:disabled` 상태, 제목 `overflow-wrap:anywhere`, 헤더·탭·페이저 링크 한 줄(nowrap), `prefers-reduced-motion`에서 전환 0.15s로 줄이고 카드·버튼 이동 제거. 입력칸은 기존 테두리 포커스 유지.
- 적용 안 함: OKLCH 토큰 전환, 폰트 교체, `overflow-x:clip`(메인 화면 noscroll 규칙과 충돌 우려), 색 대비 전체 감사. 추정: 필요하면 다음 작업.
- 바뀐 파일: `synology/app/templates/base.html`, `tests/test_hallmark_design.py`(새). 미확인: 실제 브라우저 렌더링.
## 최신 작업 (사용량 추이에 루시 추가, 2026-12-09)
- 한 일: `/usage` 그래프에 루시(자기 보고, agent_usage 표)를 점선(주황, `data-series="lucy"`)으로 추가. 세 선이 같은 시간축(`chart_points(..., span)`)을 씀. 표본이 루시만 있어도 그래프가 뜸.
- 바뀐 파일: `synology/app/{db.py(agent_usage_since),usage.py(lucy_series),ui.py,templates/usage.html}`, `tests/test_usage.py`.
- 결정(추정): 루시 값은 퍼센트(0~100)로 보고 그대로 그림. 날짜별 최고치 표는 라라 표본만(루시 열 없음).
- 미확인: 실제 브라우저 렌더링.
## 최신 작업 (PR #100 병합 충돌 해결, 2026-12-09)
- 한 일: `claude/hook-20261208-223528-50473c`에 `origin/main`(#103 포함)을 병합. `base.html`은 자동 병합됨(충돌 없음). 충돌은 `README_CLAUDE.md`뿐: 양쪽 "최신 작업" 두 섹션을 모두 남김.
- 결과(확인): 헤더 `gap:0`, `header a` padding `7px 8px` 유지(main은 gap 6px, 7px 12px). #103의 `header a.brand` 규칙(padding 7px 4px, tap-highlight, hover/active 투명, focus-visible)도 그대로.
- 결정: 200줄 제한 때문에 README의 가장 오래된 "이전 기록"(2026-12-07 이전 중복 블록)을 잘라냄(git 이력에 있음).
- 미확인: GitHub의 mergeable 표시(push는 러너가 함), 실제 브라우저 렌더링.
## 최신 작업 (헤더 아이콘 간격 줄이기, 2026-12-09)
- 한 일: `base.html` CSS에서 헤더 항목 사이 gap 6px→0, 링크 좌우 padding 12px→8px. 간격이 약 24px→16px로 줄어듦.
- 바뀐 파일: `synology/app/templates/base.html`, `README_CLAUDE.md`.
- 미확인: 실제 브라우저 렌더링. 참고 이미지(563137.jpg)는 다운로드가 HTML(143바이트)이라 못 봄(위 "참고 이미지" 문제와 같음). 원하는 간격 값은 추정.
## 최신 작업 (헤더 FIXER 글씨 눌렀을 때 배경, 2026-12-09)
- 증상: 헤더의 FIXER 글씨를 누르면 뒷배경이 이상함. 원인(추정, 브라우저 미확인): `header a.brand`가 왼쪽 padding만 4px로 줄여 둥근 알약 hover/탭 배경이 좌우 비대칭으로 보임. 모바일 기본 탭 하이라이트도 겹침.
- 수정: `base.html`의 brand 규칙에 padding 7px 4px, 작은 radius, tap-highlight 투명, hover/active 배경 없음, focus-visible 윤곽선.
- 바뀐 파일: `synology/app/templates/base.html`, `tests/test_header_brand.py`(새). 참고 이미지 없음 → 실제 렌더링 미확인.
## 최신 작업 (헤더 인박스 하나로 병합, 2026-12-09)
- 한 일: 헤더의 개인·회사 아이콘 둘을 인박스 아이콘 하나(`/inbox`)로 합침. `/inbox`는 두 레인 작업을 함께 보여주고, 안의 탭(전체·개인·회사)으로 고름(`?l=personal|company`, 모르는 값은 전체). 전체 보기에서는 카드에 레인 배지를 달고 새 작업 버튼을 두 개(개인·회사) 둠.
- 그대로 둔 것: `/personal`·`/company` 주소와 작업 상세 `/{lane}/tasks/…`(같은 화면을 렌더링, 옛 링크 호환). DB·API 형식 변경 없음. 흐름도의 개인/회사 제목 링크는 `/inbox?l=…`로 바꿈.
- 바뀐 파일: `synology/app/{ui.py,db.py(page_tasks가 lane=None 허용),icons.py(layers),flowsvg.py,templates/{base,lane}.html}`, `tests/{test_inbox_merged.py(새),test_paging.py}`.
- 결정(추정 해석): "병합"=목록 화면만 합침(작업의 lane 값은 유지). 헤더 질문 배지는 레인 화면에서만 레인별, `/inbox` 전체에서는 전체.
- 확인: 아래 최종 보고. 미확인: 실제 브라우저.
## 최신 작업 (events.tags 마이그레이션 수정, 2026-12-09)
- 원인(확인): PR #95가 schema.sql의 events에 `tags`를 넣었지만 `CREATE TABLE IF NOT EXISTS`는 기존 표를 바꾸지 않고, db.py `init_db`는 tasks·questions·owner_questions 컬럼만 보강했음. 기존 NAS DB는 `tags`가 없어 `events.record()`의 INSERT가 실패 → report_event가 500 "event could not be stored", ask_owner 텔레그램도 쓰기 뒤라 안 나감. 이전 README의 "시작 시 자동 추가"는 사실이 아니었음.
- 수정: `init_db`가 events에 `tags`가 없으면 `ALTER TABLE events ADD COLUMN tags TEXT` 실행(여러 번 실행해도 안전, 기존 행 유지). 앱 시작 시 `app.py`가 init_db를 부름.
- 바뀐 파일: `synology/app/db.py`, `tests/test_events_migration.py`(새), `README_CLAUDE.md`.
- 확인: 아래 최종 보고. 미확인: 실제 NAS(재시작·배포 후 report_event 호출로 확인 필요).
- 재현: 옛 스키마(tags 없는 events)로 DB를 만들고 `events.record()` 호출 → 수정 전 None.
## 최신 작업 (클로드러너 알림을 문서함으로, 2026-12-09)
- 한 일: 러너(gbrain-nas) 시작·완료 알림을 FIXER `POST /api/events`(에이전트 토큰, kind는 항상 runner, 텔레그램 없음)로 쌓음. 태그: `claude-runner`, 상태(started/done/failed/timeout/cancelled), 저장소, `job:<id>`. `/events?tag=...`로 걸러 보고 카드에 #태그 링크. events 테이블에 `tags` 컬럼. 처음엔 자동 추가 코드가 없어 기존 DB에서 INSERT가 실패했음(아래 2026-12-09 수정 참고).
- 텔레그램은 이제 `ask_owner`(용용이 답할 질문)만: `events.TELEGRAM_KINDS`. 다른 이벤트(pr_merged, report_result 등)는 문서함에만. 남겨 둔 것: 한도 사용률 알림(usage.py), escalated 알림(telegram.alert_escalated) — 요청 범위 밖이라 안 건드림(주인이 끄라 하면 끌 것).
- 바뀐 파일: `synology/app/{events.py,api.py,db.py,schema.sql,ui.py,templates/events.html}`, `tests/{test_events.py,test_automerge.py}`(텔레그램 기대를 문서함으로 바꿈, 새 테스트 2개).
- 러너 쪽(gbrain-nas 같은 작업의 별도 PR): `RUNNER_FIXER_URL`·`RUNNER_FIXER_TOKEN`이 둘 다 있으면 문서함에 쌓고 텔레그램 안 씀. 없으면 예전처럼 텔레그램(알림 유실 방지용 선택).
- 텔레그램으로 답 등록 — 조사 결과(구현 안 함): 가능. 방법 A(권장): FIXER 스케줄러가 `getUpdates`를 주기적으로 읽어, 질문 알림 메시지에 "답장"한 글을 `reply_to_message.message_id`로 열린 owner_question에 연결해 답으로 저장(chat id가 FIXER_TELEGRAM_CHAT_ID와 같을 때만). 필요: 보낸 message_id를 질문에 저장(새 컬럼), 마지막 update_id 저장, 답 저장 함수 재사용(ui.py의 owner answer 경로). 방법 B: setWebhook — Cloudflare Access 뒤라 `secret_token` 헤더 검증 + 해당 경로 우회가 필요. 주의: 같은 봇 토큰을 러너 `telegram-chats`도 getUpdates로 읽으므로 한 곳만 소비해야 함. 주인이 정할 것: A/B 중 선택, 답장 방식 허용 여부.
- 확인: 아래 최종 보고 참고. 미확인: 실제 텔레그램·NAS.
- NAS 반영: FIXER 재시작 + 러너 .env에 `RUNNER_FIXER_URL`(FIXER 주소)·`RUNNER_FIXER_TOKEN`(에이전트 토큰) 넣고 gbrain-nas 다시 빌드.
## 최신 작업 (질문함 탭 아이콘만, 2026-12-08)
- 한 일: 질문함 탭 세 개(에르메스·루시·용용)를 아이콘+숫자만 보이게 함. 이름은 `title`/`aria-label`("에르메스가 답한 질문 (N)" 등)에 둠. 에르메스 탭 카드 배지는 "답변 완료"(루시 보관함과 같은 표기).
- 바뀐 파일: `synology/app/templates/questions.html`, `tests/{test_question_badge.py,test_ask_lucy.py}`.
- 결정(추정 해석): "아이콘만 남기기"=탭 글자 제거, "같은 보관함 형식"=카드 표기만 통일(에르메스는 열린 질문이 없어 보관함 링크는 안 붙임).
- 확인: 전체 pytest 473개 중 472 통과, 실패 1개(탭 정규식)는 고친 뒤 관련 50개 통과. 미확인: 실제 브라우저, 참고 이미지(다운로드가 HTML이라 못 봄).
## 최신 작업 (홈 헤더 숨김·아이콘 링크, 2026-12-08)
- 한 일: 홈(`/`)에서 헤더를 뺌(`base.html`에 `{% block header %}`, `home.html`이 비움). 대신 흐름도 아이콘이 헤더 탭으로 연결: 개인/회사 패널 제목→/personal·/company, 질문함→/questions, 문서함→/events, 에르메스→/hermes, GitHub 레포→/repos, 새 "추이" 아이콘(주인 줄 오른쪽)→/usage. 에이전트 노드는 둥근 사각형 대신 원. 회사 패널도 개인처럼 왼쪽 선이 저장소 줄까지 이어짐(같은 위계).
- 바뀐 파일: `synology/app/{flowsvg.py,templates/base.html,templates/home.html}`, `tests/{test_flow.py,test_question_badge.py,test_mcp_dispatch.py}`.
- 결정(추정 해석): "개인/회사 같은 열 같은 위계"를 같은 폭·같은 x의 세로 배치 + 같은 연결선으로 해석. "작업함"은 대응 탭이 없어 링크 안 함. 홈에는 헤더 배지가 없어짐(흐름도 배지는 그대로).
- 확인: 전체 pytest 473개 중 469 통과, 실패 4개(홈 헤더 기대 테스트)는 고친 뒤 관련 72개 통과. 미확인: 실제 브라우저 렌더링, 참고 이미지(563133.jpg, 다운로드가 HTML이라 못 봄).
## 최신 작업 (용용이 답할 질문 항상 5개 버그, 2026-12-08)
- 증상: 홈 흐름도 "용용이 답할 질문"과 확인 배지가 항상 5. 참고 이미지(563104.jpg)는 다운로드가 302(로그인 리다이렉트)라 못 봄.
- 원인(추정, 화면은 못 봄): `flow._counts()`가 열린 owner_questions에 더해 status 'escalated'인 작업과 제목이 '[확인]'인 미완료 작업까지 셌음. 이 작업들은 답할 질문이 아니고 닫히지도 않아 숫자가 고정됨.
- 고침: `synology/app/flow.py` esc를 열린 owner_questions 수만으로(질문함 탭 숫자와 같음). 새 테스트 `tests/test_flow.py::test_escalated_task_does_not_count_as_owner_question`(escalated 작업 5개 → 0).
- 확인: 전체 pytest 결과는 PR 설명 참고. 미확인: 실제 브라우저·NAS 데이터.
- 사람이 정할 것: 원인이 이것이 아니면(예: 질문함 탭 자체가 5) 스크린샷 다시 필요.
## 최신 작업 (질문함 "에르메스가 답한 질문" 탭, 2026-12-08)
- 한 일: 질문함 탭을 에르메스 → 루시 → 용용 순으로 둠(기본 탭은 그대로 owner). `/questions?to=hermes`는 `status='answered'`이고 `route_to='hermes'`인 질문(에르메스 또는 무료 LLM이 루시에게 넘기기 전에 닫음)만 최근 답변 순으로 보여줌. 열린 질문·답 폼 없음.
- 루시 탭 보관함에서는 에르메스가 답한 질문을 뺌(`db.page_questions/count_questions(by_hermes=...)`). route_to가 NULL인 행도 루시 쪽에 남도록 COALESCE 사용(처음엔 NOT(NULL)로 전부 빠지는 버그가 있었음).
- 바뀐 파일: `synology/app/{db.py,ui.py,icons.py(bot-message-square),templates/questions.html}`, `tests/test_ask_lucy.py`(새 1개), `tests/test_question_badge.py`(탭 순서 갱신).
- 한계: 에르메스가 답한 뒤 루시/용용이 다시 route_to를 바꾸는 경로는 없음(추정). 에르메스와 무료 LLM 답은 구분하지 않음(답 앞 "(무료 LLM)" 표시만 다름).
- 미확인: 실제 브라우저 렌더링.
## 최신 작업 (nas-runner 연동 B, 2026-12-08)
- 한 일: `nas_runner.py`를 실제 API(nas-runner `/api/fixer/run`·`/result`, 지시서 A는 nas-runner 저장소 같은 작업의 별도 PR)에 맞춤. `start`는 `POST /api/fixer/run`, started/queued/409면 표식 `"<이름>|<UTC ISO>"` 반환(automerge.py 변경 없음). `status`는 표식을 나눠 result를 보고: running/queued·표식보다 앞선 finished → running, 이번 finished는 rc 0이면 done 아니면 failed, note는 `output_tail` 마지막 300자. 401 등 그 밖의 오류는 RunnerError. 머리 주석·`.env.example`·README(배포 연동 절) 갱신.
- 결정: 로그의 `finished_at`은 시간대가 없음. 처음엔 FIXER 프로세스 로컬 시간으로 읽었으나 FIXER 컨테이너는 UTC라 KST 시각이 9시간 뒤로 읽혀 옛 실행이 이번 완료로 잡힐 수 있었음 → 검토에서 `FIXER_NAS_RUNNER_UTC_OFFSET`(기본 +09:00)으로 읽게 고침. 초 단위라서 표식은 초로 내려 비교(`>=`).
- 바뀐 파일: `synology/app/nas_runner.py`, `synology/.env.example`, `README.md`, `tests/test_nas_runner.py`(새, 가짜 서버 8개).
- 확인: 전체 pytest 452개 통과(`-n 8`), 새 테스트 8개. 미확인: 실제 NAS 호출, NAS 컨테이너 TZ.
- 사람이 할 일: nas-runner PR 머지·배포(`NAS_RUNNER_FIXER_TOKEN`) 뒤 FIXER `.env`에 `FIXER_NAS_RUNNER_URL`·`FIXER_NAS_RUNNER_TOKEN` 넣고 FIXER 재시작.
## 최신 작업 (FIXER에 Hermes 상태 보이기, 2026-12-08)
- 조사(작업 호스트의 127.0.0.1에서 확인): 8642 API 서버는 살아 있음. `GET /health`는 키 없이 `{"status":"ok","platform":"hermes-agent","version":"0.23.6"}`. `/health/detailed`, `/v1/models`, `/api/jobs`, `/api/sessions`는 키(API_SERVER_KEY) 없으면 401. 9119 대시보드는 연결 안 됨(미확인, 쓰지 않음).
- 한 일: 헤더 bot 아이콘 → `/hermes`. `hermes_status.fetch()`가 /health로 동작 여부·버전, 키가 있으면 `/api/sessions?limit=10`으로 최근 세션을 읽음. 응답 없으면 "응답 없음". GET만 사용, Hermes 설정·키는 안 바꿈.
- 새 env: `FIXER_HERMES_URL`(기본 http://127.0.0.1:8642), `FIXER_HERMES_API_KEY`(비밀). `.env.example`에 추가.
- 바뀐 파일: `synology/app/{hermes_status.py(새),ui.py,config.py,templates/hermes.html(새),templates/base.html}`, `synology/.env.example`, `tests/test_hermes_status.py`(새, 가짜 Hermes 서버 7개).
- 확인: 새 테스트 7개 통과. 전체 pytest 441개 통과(`-n 8`).
- 미확인: 키가 있을 때 실제 `/api/sessions` 응답 모양(키가 없어 못 봄; 파서는 list 또는 sessions/data/items/results를 받고 id·title·source·last_active를 추정해 읽음). 실제 브라우저 렌더링.
## 최신 작업 (자동 병합 화면에 GitHub 저장소 자동 표시, 2026-12-07)
- `github.list_repos()`: 토큰이 닿는 저장소(보관 제외)를 `/user/repos`로 받아 10분 캐시, 실패하면 마지막 목록 유지. `automerge.known_repos()`에 합침. 새로 보이는 저장소는 기본값(자동 병합 꺼짐, CI 자동).
- CI 자동 감지: `repo_policy.ci_mode`(NULL/auto, on, off). auto면 `github.has_pr_ci()`가 `/actions/runs?event=pull_request`로 PR에서 Actions가 돈 적이 있는지 보고(1시간 캐시) has_ci를 정한다. GitHub가 답하지 못하면 예전 값(저장된 has_ci 또는 NO_CI_DEFAULT). 기존 저장 행은 컬럼 추가로 모두 auto가 된다.
- 작업 만들기 폼의 저장소 목록(`ui.py`)은 그대로 FIXER_REPOS + 그 레인 작업 저장소.
- fine-grained 토큰은 Checks 권한이 없어 check-runs가 403(NAS에서 확인). `github.check_runs`가 403이면 `/actions/runs?head_sha=`(Actions: Read)로 읽음. 다른 오류는 그대로 올림.
## 최신 작업 (Hermes 키트를 호스트 네트워크로, 2026-12-07)
- 문제: FreeLLMAPI(`HOST=127.0.0.1`, host 네트워크)와 FIXER(`FIXER_BIND_HOST=127.0.0.1:8830`)가 NAS 루프백에서만 들어서, 브리지 컨테이너인 Hermes는 host-gateway(#66)로도 둘 다 못 닿음.
- 고침: `deploy/hermes/docker-compose.yml` `network_mode: host`(extra_hosts·ports 뺌), `config.yaml` 웹훅 `host: 127.0.0.1`(Hermes 문서의 adapter 설정 `host`), .env.example·README URL을 `127.0.0.1:3001/v1`, `127.0.0.1:8830`, `127.0.0.1:8644`로.
- 확인 못 함: Hermes 웹훅 기본 바인드 주소(문서에 없음). 다른 PC에서 8644가 열리면 DSM 방화벽으로 막기(README).
## 최신 작업 (Hermes 없이 FreeLLMAPI 직접 연결, 2026-12-07)
- 한 일: `FIXER_QUESTION_ROUTE=llm` 추가. FIXER가 개인 질문마다 `FIXER_QA_LLM_URL`(NAS FreeLLMAPI `http://127.0.0.1:3001`, FIXER는 host 네트워크)을 한 번 부름. 질문 + 작업 사실(비밀값 지움)을 보내고 JSON `{action: answer|escalate, text, reason}`만 받음.
  - answer → `db.answer_from_first_responder`로 닫음(답 앞 `(무료 LLM) `, 이벤트 actor `llm`). 아직 route_to='hermes'일 때만 닫아서 늦은 답이 루시 질문을 건드리지 않음.
  - escalate·오류·엉뚱한 답 → 바로 루시(`hand_to_lucy` + question_asked 웹훅). 스레드가 죽어도 기존 `FIXER_HERMES_TIMEOUT_MIN` 폴백이 루시로 보냄(같은 route_to·hermes_sent_at 열 재사용).
  - 회사 질문은 그대로 루시만. 작업 다시 실행은 무료 모델에 맡기지 않고 루시에게 넘김.
  - `spec_prompt.chat()`로 OpenAI 호환 호출을 뽑아 llm_expand와 같이 씀.
- 새 env: FIXER_QA_LLM_URL, FIXER_QA_LLM_KEY(비밀), FIXER_QA_LLM_MODEL.
- 확인: `tests/test_llm_first.py` 10개, 전체 412개 통과(`-n 8`).
- Hermes 역할·`deploy/hermes/`는 남겨 둠(`FIXER_QUESTION_ROUTE=hermes`일 때만 쓰임). 안 쓰기로 확정하면 지워도 됨.
- 남은 일(사람): NAS FIXER `.env`에 `FIXER_QUESTION_ROUTE=llm`, `FIXER_QA_LLM_URL=http://127.0.0.1:3001`, `FIXER_QA_LLM_KEY`, `FIXER_QA_LLM_MODEL=auto` 넣고 재시작. 쉬운 질문 하나로 확인.
## 최신 작업 (FIXER가 단순 PR을 직접 병합·배포·기록, 2026-12-07)
- 한 일: 라라 작업이 PR을 열면 FIXER가 CI 대기 → squash 병합 → 배포 → main CI 확인까지 서버에서 하고, 예외일 때만 루시에게 job_ended 웹훅을 보냄(payload에 `event_type`: needs_review·conflict·ci_failed·deploy_failed·main_ci_red·questions, `rules_failed`, `detail`).
- 새 모듈: `automerge.py`(정책·규칙·상태머신), `github.py`(REST), `nas_runner.py`(배포). 상태는 새 테이블 `task_pipeline`(단계 ci_wait/deploy_wait/mainci_wait/review/done/handed_off/closed), 정책은 `repo_policy`. 둘 다 schema.sql(idempotent). 스케줄러 tick이 `automerge.process_all()`로 한 칸씩 진행(블로킹 대기 없음).
- 저장소당 1작업: `tachikoma.run_pass`가 `automerge.repo_blocker`로 같은 저장소의 실행 중 작업/열린 PR을 보면 `dispatch_status=waiting_repo`와 사유(dispatch_note)를 남기고 건너뜀. 열린 PR(review 단계) 차단은 GitHub 토큰이 있을 때만(PR 상태를 알 수 없으면 영원히 막히므로).
- 병합 규칙(모두 만족): CI green(없으면 작업 요약에 `N passed, 0 failed`), mergeable_state clean, 열린 질문 없음, 위험 파일(Dockerfile, docker-compose*, *.env*, workflows, 경로에 auth/token/secret/permission/access) 없음, diff에 데이터 삭제 마이그레이션·파일 권한 변경 명령·docker.sock 추가 없음. 하나라도 실패하면 병합 안 하고 루시를 깨움(규칙 이름 포함).
- 기본 정책: menkinds/fixer, menkinds/parts 자동 병합 켬(parts는 CI 없음), 그 외 꺼짐. UI `/repos`(헤더 git-merge 아이콘, 100개씩 `?page=N`)에서 수정. 토큰이 비면 자동 병합 전체가 꺼지고 예전처럼 루시를 깨움.
- 충돌: FIXER가 후속 작업(같은 저장소, triage now, base=같은 브랜치, "origin/main 병합" 지시)을 만들고 루시는 안 깨움. 같은 흐름에서 두 번째 충돌이면 `conflict`로 깨움.
- 이벤트: 행동마다 events 1건(actor tachikoma; pr_merged, deploy, ci, pr_closed) + 텔레그램 한 줄.
- 새 env: FIXER_GITHUB_TOKEN, FIXER_NAS_RUNNER_URL, FIXER_NAS_RUNNER_TOKEN, FIXER_CI_TIMEOUT_MIN(기본 20). `.env.example`에 추가. docker-compose·Dockerfile은 안 건드림.
- 테스트: `tests/test_automerge.py`(26개: 잠금, 규칙별 차단, 예외만 웹훅, 충돌 후속, 이벤트). GitHub·nas-runner·웹훅은 모킹.
- 확인 못 한 것: nas-runner 실제 API 모양(가정: POST /tasks/{name}/run, GET /runs/{id}), 실제 GitHub 호출.

---
# 이전 기록
## 최신 작업 (Hermes 1차 담당 역할 + 배포 키트, 2026-12-07)
- 한 일: FIXER에 `hermes` 역할 추가. 문서 기준 Hermes **v0.23.6**(2026-12-01).
  - 토큰 `FIXER_HERMES_TOKEN`(루시와 별개). 레인은 personal만(회사 작업은 안 보임). `/api/`에서는 403, `/mcp`만 됨(`auth.py` `MCP_ONLY`).
  - 서버 허용 목록 `mcp.HERMES_TOOLS`: list_tasks, get_task, create_task(triage 항상 now, personal), list_questions(to=lucy만), answer_question(action=close만, 답 앞에 "(Hermes) "), report_event(kind: ci/question_answered/routine_failed/other, actor hermes), escalate_to_lucy(새). 나머지는 모두 403. tools/list도 이 목록만 보임. `call_tool(..., role)`, `handle(..., role)`, `mcp_caller`는 (lanes, scope, role) 3개 반환.
  - `escalate_to_lucy`: `questions.route_to='lucy'`로 바꾸고 기존 루시 웹훅(question_asked) 발사. 두 번째 호출 409.
  - 질문 라우팅: `FIXER_QUESTION_ROUTE=hermes` + Hermes 웹훅 URL·시크릿 둘 다 있을 때 personal 질문의 question_asked를 Hermes에 먼저 보냄(`question_route.py`). Hermes가 실패하면 바로 루시로. `FIXER_HERMES_TIMEOUT_MIN`(기본 10)분 안에 답·올림이 없으면 `fallback_pass()`가 루시로 보냄(스케줄러 틱 + 60초 별도 스레드). company 질문과 job_ended는 그대로 루시만.
  - Hermes 웹훅 서명: Hermes 문서의 `generic` 방식(X-Webhook-Timestamp + X-Webhook-Signature-V2 = HMAC-SHA256 hex of `<ts>.<body>`). Bearer 헤더는 Hermes가 안 받는다고 문서에 있음.
  - DB: `questions.route_to`, `questions.hermes_sent_at` 열(기존 DB는 init_db가 ALTER).
  - 새 env: FIXER_HERMES_TOKEN, FIXER_HERMES_WEBHOOK_URL, FIXER_HERMES_WEBHOOK_SECRET, FIXER_QUESTION_ROUTE, FIXER_HERMES_TIMEOUT_MIN (`synology/.env.example`에 추가).
  - 배포 키트 `deploy/hermes/`: docker-compose.yml, .env.example, config.yaml(모델·MCP·웹훅 route·내장 도구 끔), SOUL.md(한국어 페르소나), README.md.
- 바뀐 파일: `synology/app/{auth,config,db,mcp,scheduler,schema.sql}`, `synology/app/question_route.py`(새), `synology/.env.example`, `deploy/hermes/*`(새), `tests/test_hermes.py`(새).
- 확인: `tests/test_hermes.py` 22개(허용/차단 호출, 서명, 10분 폴백, 키트 규칙) 통과. 전체 pytest 364개 통과(`-n 4`, 약 7분, 키트 규칙 테스트 추가 전 실행; 그 테스트 1개는 따로 통과).
- 남은 일(사람): 실제 Hermes 컨테이너로 연결 확인 안 함(이 환경에서 못 돌림). 아래 질문 참고.
## 질문
- Hermes 문서에 `agent.disabled_toolsets` 키와 도구 이름(terminal, file, browser, web, search, vision, cronjob, delegation)은 있으나 "terminal을 끌 수 있다"는 확정 문장은 없음. 처음 띄운 뒤 `hermes tools`로 꺼졌는지 확인 필요.
- config.yaml·SOUL.md를 `:ro`로 마운트함. Hermes가 시작 때 config를 쓰려 하면 실패할 수 있음(README에 해결법).
- 이미지 태그는 문서의 `stable` 기본값. 정확한 번호 태그 형식(0.23.6)은 확인 못 함.
- 지시에는 "작업 다시 실행"이 쉬운 일이지만 허용 도구 목록에 resend_task가 없어서, SOUL.md는 새 후속 작업(create_task, triage now)으로 하게 함. resend_task 허용이 필요하면 `HERMES_TOOLS`에 추가.

---
## 질문
- 카드의 '레인 배지': 실제 에이전트 카드는 활성/대기 배지만 있고 개인/회사 배지는 stub 카드에만 있음. '내용 그대로' 요구에 따라 바꾸지 않음.

---

(더 오래된 기록은 git 이력 참고: 줄 수 제한 200줄 때문에 이 병합에서 잘라냄)
## 최신 작업 (메인 페이지 스크롤 고정, 2026-12-09)
- 한 일: 메인(`/`, home.html)만 스크롤이 안 되게 고정. base.html에 `bodyclass` 블록을 추가하고 home.html이 `noscroll`을 지정. CSS `body.noscroll`(+`html:has`)이 overflow hidden, main 높이 100dvh, 흐름도 SVG 높이를 화면에 맞춤. 다른 화면은 그대로.
- 바뀐 파일: `synology/app/templates/{base,home}.html`, `tests/test_home_noscroll.py`(새), `README_CLAUDE.md`.
- 확인: 새 테스트와 헤더·인박스 테스트 통과. 전체 pytest는 느려서 마지막 결과는 최종 보고 참고.
- 미확인: 실제 브라우저 렌더링. 작은 화면에서 에이전트 카드 모달은 자체 스크롤(overflow-y:auto)이라 영향 없을 것으로 추정.
## 최신 작업 (폰 확대·축소 막기, 2026-12-09)
- 한 일: `base.html`·`oauth.py` viewport에 maximum-scale=1, user-scalable=no 추가. `base.html` CSS에 `touch-action:pan-x pan-y`(핀치·더블탭 확대 방지).
- 테스트: tests/test_tasks.py `test_viewport_blocks_zoom`.
- 미확인: 실제 폰. iOS Safari는 user-scalable=no를 무시하므로 touch-action이 막는지 확인 필요(추정).

## 2026-12-09 러너가 README에서 지웠던 기록 복구 #2026-12
FIXER 작업지시서의 '200줄 이하' 규칙 때문에 러너 작업이 지운 줄. 지우면 안 되는 기록이라 되살림.

### c1b31b3에서 지워졌던 줄 (git 이력에서 복구, 글자 그대로)
# 이전 기록
## 질문
none

# 이전 기록

## 질문
none

## 최신 작업 (홈 에이전트 카드: Esc로 닫기, 2026-12-07)
- 한 일: PR #48에서 빠진 "Escape로 카드 닫기"를 추가. 에이전트 카드(`#agent-panel`)가 보일 때 Esc를 누르면 `show("")`로 닫고, 카드를 연 노드가 아직 있으면 그 노드에 포커스를 돌려줌.
- 바뀐 파일: `synology/app/templates/home.html`(스크립트 끝, `opener` 변수 + `document` keydown), `tests/test_flow.py`(테스트 1개).
- 안 바뀐 것: 개인/회사 분리(회사 화면은 도표·카드 없음), 다른 동작.
- 확인 방법: `env -u PYTHONPATH python3 -m pytest -q -n 4`. 새 테스트는 스크립트 문자열 검사(기존 테스트 방식).
- 남은 일: 브라우저에서 직접 Esc 동작 확인 안 함.

# 이전 기록

## 질문
none

# 이전 기록

## 질문
none

# 이전 기록

### 2fc36f4에서 지워졌던 줄 (git 이력에서 복구, 글자 그대로)
## 최신 작업 (에이전트 카드를 화면 가운데 모달로, 2026-12-07)
- 한 일: 도표 에이전트 노드를 누르면 카드가 화면 정중앙 팝업(`#agent-modal` > `#agent-dialog`, `position:fixed`, flex 중앙)으로 뜸. 도표 위 인라인 패널(`#agent-panel`)은 없앴고 자리도 안 남김(모달은 도표 뒤 DOM, 숨김일 땐 `display:none`).
- 닫기: X 버튼(Lucide `x`), 배경 클릭, Esc. 닫으면 눌렀던 노드로 포커스 복귀. 열려 있는 동안 `body{overflow:hidden}`로 뒤 스크롤 막음, 배경 어둡게(rgba .62), Tab은 X 버튼에 고정(간단한 포커스 가둠).
- 크기: `width:min(420px, 100vw - 32px)`, `max-height:100dvh - 32px`, 넘치면 팝업 안에서 스크롤. `role="dialog" aria-modal="true"`, aria-label은 열 때 "<이름> 에이전트 카드"로 설정.
- 카드 내용·폴링 갱신은 그대로(카드는 모달 안에 있고 하나만 보임). 같은 노드 다시 누르기로 닫는 동작은 없어짐(배경이 가려서 누를 수 없음). 18e90090(Esc 닫기) 포함.
- 바뀐 파일: `synology/app/templates/{home,base}.html`, `tests/test_flow.py`.
- 확인: 모달 마크업·인라인 패널 없음·스크립트 문자열 테스트 갱신. 실제 브라우저 400px/데스크톱 확인은 못 함(이 환경 크롬에 libglib 없음) → 배포 후 눈 확인 필요.
- 재현: `env -u PYTHONPATH python3 -m pytest -q -n 4`.

### 26f2a65에서 지워졌던 줄 (git 이력에서 복구, 글자 그대로)
## 최신 작업 (헤더 아이콘 간격 줄이기, 2026-12-09)
- 한 일: `base.html` CSS에서 헤더 항목 사이 gap 6px→0, 링크 좌우 padding 12px→8px. 간격이 약 24px→16px로 줄어듦.
- 바뀐 파일: `synology/app/templates/base.html`, `README_CLAUDE.md`.
- 미확인: 실제 브라우저 렌더링. 참고 이미지(563137.jpg)는 다운로드가 HTML(143바이트)이라 못 봄(위 "참고 이미지" 문제와 같음). 원하는 간격 값은 추정.

### 485447a에서 지워졌던 줄 (git 이력에서 복구, 글자 그대로)
## 최신 작업 (PR #101 병합 충돌 해결, 2026-12-09)
- 한 일: `origin/main`(#100 간격·#103 로고 포함)을 #101 브랜치에 병합. `base.html`은 자동 병합: 헤더에 `/inbox` 링크 하나만, 간격 gap 0·padding 7px 8px, brand 규칙 유지. 충돌은 README_CLAUDE.md와 보관 기록뿐: README는 main 내용 + 이 항목, 보관 기록은 main 것.
- 결정: README 중복된 "헤더 아이콘 간격" 섹션 하나 제거.

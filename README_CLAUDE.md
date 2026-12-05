# README_CLAUDE (/save)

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
## 이번 작업 (텔레그램 발신 알림 채널, 2026-12-05)
- 한 일: 텔레그램 **발신 전용** 채널 추가. 웹훅 없음, 롱폴링 없음, HTTP 라우트 없음. Cloudflare Access/DNS 변경 없음(필요 없음). Dockerfile/docker-compose 변경 없음(이미지 재빌드 불필요).
- 새 모듈 `synology/app/telegram.py`: `send(text, alert_key=None, *, api_base=None)` → `disabled|sent|duplicate|failed`, 절대 raise 안 함. `alert_escalated(task)` → 키 `escalated:{task_id}`. 표준 라이브러리 `urllib`만 사용. 테스트용 `telegram.API_BASE`(모듈 변수)와 `api_base` 인자. 새 env 키 없음.
- 켜짐 조건: `FIXER_TELEGRAM_BOT_TOKEN`과 `FIXER_TELEGRAM_CHAT_ID`가 둘 다 trim 후 비어 있지 않을 때만. 아니면 네트워크 연결 0.
- 중복 방지: 새 테이블 `telegram_alerts(alert_key PK, day, sent_at)` (schema.sql, `CREATE IF NOT EXISTS`라 옛 DB도 init_db에서 생성). 날짜는 Asia/Seoul. 전송 성공 뒤에만 기록(실패하면 같은 날 재시도 가능).
- 호출 위치: `tachikoma.send_personal`(release_failed_send 뒤 escalated일 때), `scheduler.apply_job`/`poll_once`(retry, 404 한도, stale_send 뒤 escalated일 때). db.py는 텔레그램을 모름.
- 비밀: `FIXER_TELEGRAM_CHAT_ID`를 PLAIN_KEYS에서 SECRET_KEYS로 옮김 → logging_setup과 `tachikoma._scrub`이 가림. 실패 시 로그에는 예외 타입만. 메시지는 레인·제목(80자)·task id·scrub한 노트(120자)만.
- `.env.example`: 텔레그램 두 키의 주석만 바꿈(`optional` 포함, "unused in code" 삭제). 값은 비어 있음.
- 테스트: 새 `tests/test_telegram.py`(꺼짐 4종, POST 본문, 같은 키 하루 1회/다음 날 재전송, 서울 자정 경계, 3회 실패 → 정확히 1 POST, 꺼짐이면 0 POST, 폴링 경로, 가짜 500 → escalated 유지 + 로그에 토큰/chat id 없음, 라우트 없음). `env -u PYTHONPATH pytest -q` (새 venv, `pip install -e "synology[dev]"`) → 129 passed.
- 이 작업에 **없는 것**: 사용량·토큰 임계값 알림(`FIXER_USAGE_ALERT_PCT`, `FIXER_USAGE_ALERT_RATIO`는 여전히 미사용). 다음 작업이 `telegram.send(text, alert_key)`를 재사용한다.
- 소유자 할 일: 텔레그램 봇을 만들고 `FIXER_TELEGRAM_BOT_TOKEN`, `FIXER_TELEGRAM_CHAT_ID`를 라이브 NAS `.env`에만 넣는다(채팅·git에 넣지 말 것). 그 뒤 컨테이너를 재생성한다(예: `bot-update-fixer`).
- 미확인: GitHub Actions(pytest, docker-build) 결과(이 박스에서 못 봄), 실제 텔레그램 API 호출(가짜 서버로만 시험), 같은 날 두 프로세스가 동시에 보내는 경쟁(추정: 에스컬레이션은 한 번만 일어나므로 영향 작음).
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && env -u PYTHONPATH v/bin/pytest -q tests/test_telegram.py`

---

## 이번 작업 (구글 태스크 가져오기, 복사 전용, 2026-12-05)
- 이 작업은 구글 태스크를 지우거나 고치지 않는다. FIXER로 복사만 한다. 삭제는 나중의 별도 작업(가져오기 보고서 확인 + 소유자 2차 OK 후).
- 라이브 가져오기는 머지·배포 뒤에 Lucy가 `POST /api/import`로 실행한다. 이 작업은 가짜 fixture로만 시험했다. 구글 토큰, NAS `.env` 키, docker-compose/Dockerfile 변경은 없다(재빌드 불필요, 앱 코드는 `bot-update-fixer`로 배포).
- 새 모듈 `synology/app/gtasks_import.py`: `build_report(data, dry_run)`. 모양 두 가지(canonical `lists[].tasks[]`, API `items[].items[]`, 최상위 배열) 허용.
- 매핑: 목록 `menkinds/*`(대소문자 무시, trim) → personal, `HALO` → company, 나머지는 건너뜀(`skipped_unknown_list`). `completed` → `archived`, 그 외 → `new` + triage NULL. triage는 절대 안 정함(`is_eligible` false, 전송 안 됨).
- `source_key`=`gtasks:{id}`. 재실행은 기존 행을 안 고침(`already`), 제목이 다르면 `title_differs`. 같은 제목 + source_key 없음은 새로 넣고 `title_collisions`에 적음. deleted/빈 id/빈 title은 건너뜀. 노트 없으면 body NULL + `missing_notes`. `due`는 ISO면 원문 저장, 아니면 NULL. updated/created가 ISO면 created_at으로 사용.
- 스키마: `tasks.due TEXT`(schema.sql + `db.NEW_COLUMNS`), `_row()`에 `source_key`, `due` 추가.
- CLI: `fixer import [--dry-run] [--report PATH] FILE` (stdout = JSON 보고서). 종료 코드 0 / 파일 없음·JSON 오류 1 / 인자 오류 2.
- API: `POST /api/import` (두 레인 토큰=Lucy만; Lara/Motoko 403, 쓰기 없음). 본문은 스냅샷 그대로 또는 `{"dry_run":true,"data":{...}}`. 모양 오류는 400. `tachikoma.kick()` 호출 안 함. MCP 변경 없음.
- UI: lane 페이지에 `보관` 섹션(archive 아이콘, `archived`는 더 이상 "기타"가 아님). 상세 페이지에 기한(KST) 표시.
- 결정: 가져오기는 한 `BEGIN IMMEDIATE` 트랜잭션. dry-run은 쓰기 없이 같은 보고서. parent는 평면으로 가져오고 `parent_tasks`에 기록.
- 테스트: `env -u PYTHONPATH pytest -q` (새 venv, `pip install -e "synology[dev]"`) → 114 passed. 새 `tests/test_gtasks_import.py` + `tests/fixtures/*.json`. 훅 서버 0 요청, `run_pass()`도 전송 안 함을 확인.
- 미확인: GitHub Actions(pytest, docker-build) 결과(이 박스에서 못 봄), 브라우저 렌더, docker build 로컬 미실행.
- 다음: 머지 + 배포 후 Lucy가 GBrain `list_tasks`로 스냅샷을 만들어 `/api/import`(먼저 dry_run) 실행하고 실제 목록의 확인 보고서를 만든다.
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && env -u PYTHONPATH v/bin/pytest -q tests/test_gtasks_import.py`

---

## 이번 작업 (CI 수집 오류 수정: tests/__init__.py, 2026-12-05)
- 원인: `tests/test_scheduler.py:12`가 `from tests.test_mcp_dispatch import ...`를 씀. `tests/`에 `__init__.py`가 없어서 맨 `pytest`(CI)는 `tests` 패키지를 못 찾음. `python3 -m pytest`는 cwd가 sys.path에 들어가서 로컬에서는 통과했음.
- 변경: 빈 `tests/__init__.py` 추가. 이것만. 테스트 코드와 앱 코드는 그대로.
- 확인: 새 venv + `pip install -e "synology[dev]"` + `env -u PYTHONPATH pytest -q` → 101 passed, 오류 0. 파일을 빼면 같은 명령이 수집 오류를 냄(아래 줄 참고).
- 미확인: GitHub Actions 실제 결과(이 박스에서 못 봄).
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && v/bin/pytest -q`

---
## 이번 작업 (타치코마 스케줄러: 훅 폴링 + 5시간 한도 재개, 2026-12-05)
- `synology/app/scheduler.py` 실제 구현. `FIXER_ENABLED=1`이면 lifespan에서 스레드 시작(기본 0 = 시작 안 함, 폴링 없음). 틱마다 (a) 폴링 (b) `FIXER_DISPATCH=1`일 때만 `tachikoma.run_pass()`. 15초 kick 루프는 그대로.
- 폴링: personal의 job_id 있고 (sent 또는 running) 작업만. `GET <훅 origin>/api/jobs/<id>`, 같은 Bearer + UA. 판정과 쓰기는 `db.apply_poll`의 한 `BEGIN IMMEDIATE` 안(job_id/상태가 바뀌었으면 무시).
- done → `done` + pr_url + summary(500자). timeout/cancelled → `failed`(pr_url 유지, error를 note로, 재전송 없음). queued/running/5xx/네트워크 오류 → 그대로.
- failed + 한도(`quota.status=rejected`, 또는 `hit your`+`limit`, `5-hour limit`, `7-day limit`) → `dispatch_status=waiting_limit`, retry_count 불변, claimed_by 비움, status는 `resume_status`로 복원, `next_attempt_at`=reset(5h → 7d → 있는 것 → now+`FIXER_LIMIT_FALLBACK_SECONDS`). job_id는 다음 전송까지 유지.
- 그 밖의 failed → retry_count+1, 백오프(`FIXER_RETRY_BACKOFF_SECONDS`, 기본 60,300,900), MAX_SENDS(3)에서 escalated. 훅 POST 실패(`release_failed_send`)에도 같은 백오프.
- 404(JSON 본문) 연속 3회 → 일반 실패. 카운터는 메모리(재시작하면 0, 추정: 영향 작음). `sending` + job_id 없음 + dispatched_at 60초 초과 → POST 실패로 처리.
- `db.is_eligible`: next_attempt_at 미래면 불가, job_id가 있어도 dispatch_status가 waiting_limit/failed면 가능. `claim_task(sending=True)`가 resume_status 저장, job_id·next_attempt_at 비움. 동시 실행 수는 `FIXER_MAX_CONCURRENT`(1~5, 기본 1).
- 새 컬럼 `next_attempt_at`, `resume_status`(schema.sql + NEW_COLUMNS). 새 설정 4개(config.py DEFAULTS+검증, .env.example에 주석). `waiting_limit`은 dispatch_status만.
- UI: lane 카드·상세에 clock 아이콘 + `한도 대기` + `MM-DD HH:MM KST`. icons.py에 `clock` 추가.
- 결정: `is_eligible`은 repo를 보지 않음(repo 없는 작업이 blocked 표시를 받아야 해서). repo 없으면 `send_personal`이 보내지 않음. `blocked`는 계속 적격(repo 추가 뒤 전송). DISPATCH=0 shadow 표시는 waiting_limit을 덮어쓰지 않음. company는 스텁 그대로, 폴링 안 함.
- 15초 kick 루프도 run_pass를 돌리므로, 기한 지난 재시도는 FIXER_ENABLED=0이어도 재전송됨. 폴링(한도 대기 진입)만 ENABLED=1 필요.
- 테스트: `python3 -m pytest -q` → 101 passed. 새 `tests/test_scheduler.py`(가짜 훅, 라이브 호출 없음), `test_mcp_dispatch.py`의 재시도 테스트는 백오프를 과거로 옮겨 가며 에스컬레이션 확인.
- 미확인: GitHub Actions CI(pytest, docker-build) 결과(이 박스에서 못 봄), 실제 훅 응답과의 통신, 브라우저 렌더. 라이브 앱·라이브 task(edff0306…)는 건드리지 않음.
- 다음: 머지 후 소유자가 라이브 `.env`에 `FIXER_ENABLED=1` 설정 + NAS 이미지 재빌드 필요(기본값이 0).
- 재현: `python3 -m pytest -q tests/test_scheduler.py tests/test_mcp_dispatch.py`

---

## 이번 작업 (웹 폼 저장소 필드, 2026-12-05)
- 추가: 생성·수정 폼에 선택 필드 `저장소`(name=repo, `<datalist>` 콤보박스: 목록 선택 + owner/name 직접 입력).
- 제안 목록(`ui.repo_choices(lane)`): `FIXER_REPOS`(쉼표 목록, `db.norm_repo`로 걸러냄) + 같은 lane 작업의 repo. 중복 제거. 다른 lane repo는 안 나옴. GitHub API 호출 없음.
- 검증은 `db.norm_repo` 재사용(새 정규식 없음). 잘못된 값 → 400 + `repo must look like owner/name`, 폼 다시 표시(입력값 유지). 수정 폼은 항상 `repo`를 보내서 빈 값 = NULL로 지움.
- 표시: lane 카드와 상세 페이지에 repo 배지. 상세는 "저장소: 없음"도 표시.
- `config.py` PLAIN_KEYS에 `FIXER_REPOS` 추가. `.env.example`에 optional 주석 + 빈 값으로 추가.
- 변경 파일: `synology/app/ui.py`, `config.py`, `templates/{new,task,lane}.html`, `.env.example`, `tests/test_tasks.py`, `tests/test_mcp_dispatch.py`, 이 파일.
- 디스패치 변경 없음: `tachikoma.py`, `db.is_eligible`, kick 호출, 훅 페이로드 그대로. 현재 규칙: 적격(approved, 또는 new+now, job_id 없음, sent 아님, retry<3)이면 kick/15초 틱에 전송. DISPATCH=0은 shadow만. DISPATCH=1 + personal + repo 없음 → blocked("repo is missing"). later/prep 작업은 repo가 있어도 적격 아님. company는 stub.
- 테스트: `python3 -m pytest -q` → 84 passed. 새 테스트 6개(필드 존재, 생성/표시/지우기, 빈값·누락 → null, 400, 제안 목록 lane 분리, held 작업은 안 보내짐).
- 미확인: GitHub Actions CI 결과(이 박스에서 못 봄), 브라우저 렌더 확인(chromium 없음), docker-build 로컬 미실행. 라이브 앱·라이브 task는 건드리지 않음.
- 다음: 머지 후 NAS 재빌드 필요(앱 코드 변경). `.env`에 `FIXER_REPOS`는 선택.
- 재현: `python3 -m pytest -q tests/test_tasks.py tests/test_mcp_dispatch.py`

---

## 이번 작업 (CI 빨강 수정: Pillow dev 의존성, 2026-12-05)
- 원인: PR #12의 `tests/test_pwa.py`가 PIL을 import. `synology[dev]`에 Pillow 없음 → `ModuleNotFoundError: No module named 'PIL'`.
- 변경: `synology/pyproject.toml` dev에 `pillow>=10` 추가. 런타임 `dependencies`는 그대로(`synology/app/`에서 PIL import 검색 결과 0건).
- 추가 발견: Pillow를 넣으면 `tests/test_fixer.py::test_no_update_feature`가 추적 중인 PNG를 `read_text()`로 읽다 UnicodeDecodeError로 실패. PNG 6개가 #12에서 추적 파일이 되었기 때문. 이 테스트에서 디코딩 불가 파일은 건너뜀(텍스트 검사는 유지). PIL 이미지 크기 검사는 그대로.
- 확인: 깨끗한 venv에서 `pip install -e "synology[dev]"` → `import PIL` exit 0(13.0.0). `pytest -q` → 78 passed.
- 변경 없음: ci.yml, Dockerfile, compose, `.env.example`, `synology/app/`.
- 미확인: GitHub Actions 실제 결과(이 박스에서 CI 못 봄). docker-build 잡은 로컬에서 안 돌림.
- 재현: `python3 -m venv v && v/bin/pip install -e "synology[dev]" && v/bin/pytest -q`

---

## 이번 작업 (타치코마 눈 아이콘 + PWA, 2026-12-04)
- 추가: `synology/app/static/icons/icon.svg`(요청서 SVG 그대로), PNG 6개(icon-512, icon-192, apple-touch-icon 180, favicon-32, favicon-48, icon-512-maskable), `static/manifest.webmanifest`, `static/sw.js`(캐시 없음).
- 렌더: cairo·rsvg가 이 박스에 없어 `pip install resvg-py`로 SVG를 512로 렌더(resvg), Pillow LANCZOS로 축소. 새 그림 없음.
- `app.py`: `/sw.js` 라우트(text/javascript, Cache-Control no-cache)와 `/static` StaticFiles 마운트를 UI 라우터보다 먼저 등록.
- `base.html`: `<head>`에 요청서 태그 7개, `</body>` 앞에 가드된 register 스크립트. CSS·헤더는 그대로.
- `pyproject.toml`: package-data에 `static/*`, `static/icons/*` 추가(Docker 빌드가 `pip install .`라서 필요).
- 테스트: `tests/test_pwa.py` 신규. `tests/test_tasks.py::test_ui_html_features`는 `<script` 없음 검사를 "페이지마다 register 스크립트 1개만"으로 바꿈. `python3 -m pytest -q` → 78 passed.
- 변경 없음: Docker, compose, `.env.example`, auth/mcp/api/tachikoma/db/scheduler.
- 미확인: 실제 브라우저 설치(Chrome/iOS), Cloudflare Access 뒤 manifest 쿠키 동작, 렌더 화면 눈으로 확인.
- 다음: 머지 후 NAS 재빌드 필요(앱 코드 변경). Access에서 /static, /sw.js 경로가 막히지 않는지 소유자가 확인.
- 재현: `python3 -m pytest -q tests/test_pwa.py`

---
Dispatch test 2 2026-12-04

## 이번 작업 (OAuth 커넥터, 2026-12-04)
- 요청: Grok Bot/Cursor가 URL만으로 FIXER MCP에 OAuth(DCR + Cloudflare Access Google 로그인 + 동의 화면 + 토큰)로 연결.
- 새 `synology/app/oauth.py`(APIRouter, UI 라우터보다 먼저 include): well-known 2종(각 2경로), `POST /oauth/register`(20회/시간/IP), `GET·POST /oauth/authorize`, `POST /oauth/token`(30회/분/IP, PKCE S256, 코드 1회·10분).
- 동의/결과 화면은 독립 HTML(요청서 CSS 그대로, base.html 안 씀). Allow/Deny 뒤 HTTP 200 + `계속` 링크(302·meta refresh·script 없음). CSP·no-store 헤더.
- 리다이렉트 호스트 기본: claude.ai, claude.com, cursor.com, www.cursor.com, grok.com. `FIXER_OAUTH_REDIRECT_HOSTS`는 추가만. localhost/127.0.0.1은 http 허용. fragment 금지.
- `Cf-Access-Authenticated-User-Email` 헤더 필수(없으면 403). `FIXER_OAUTH_ALLOWED_EMAILS`(비밀키 취급)가 있으면 그 목록만. 이메일은 저장·로그하지 않음.
- 토큰: `fxo_` + 32바이트 랜덤, DB에는 SHA-256만. 90일. OAuth 토큰 = LUCY 토큰과 같은 lane(personal, company). scope read는 list_tasks/get_task만(쓰기 도구는 isError+403). tools/list는 전부 7개.
- `auth.py`: `mcp_caller`(lane 토큰 먼저, 그다음 OAuth). `/mcp` POST·GET만. `/api/`는 변경 없음(OAuth 토큰 401). `/mcp` 401에 `WWW-Authenticate: Bearer realm="fixer", resource_metadata="<base>/.well-known/oauth-protected-resource"`.
- `schema.sql`에 oauth_clients/requests/codes/tokens 추가(IF NOT EXISTS). `icons.py`에 plug 추가. `config.py`에 새 키 3개. `cli.py`에 `oauth-list`, `oauth-revoke <id>`. `.env.example`에 OAuth 섹션(3키 모두 optional 주석).
- 테스트: `tests/test_oauth.py` 신규. `python3 -m pytest -q` → 71 passed.
- 렌더 확인(390x844, 1280x800): 미실시. 이 박스에 chromium/playwright 없음. 통과로 주장하지 않음.
- 못 한 것: menkinds/studios, menkinds/parts 저장소는 읽지 못함(접근 안 함). 요청서의 사양만 보고 구현. 실제 STUDIOS 구현과의 차이는 미확인.
- 결정: 동의 요청 id는 1회용(POST 때 삭제). 토큰 엔드포인트는 코드 검증 실패 시에도 코드를 소모. 클라이언트 IP는 `Cf-Connecting-Ip` 우선(추정: Cloudflare 뒤에서 유효).
- 다음: 머지 후 NAS 재빌드 필요(앱 코드 변경). `.env` 필수 키 없음. 소유자가 Access bypass 경로를 추가해야 함: /mcp, /.well-known/oauth-authorization-server(+/mcp), /.well-known/oauth-protected-resource(+/mcp), /oauth/register, /oauth/token. 실제 Grok/Cursor 연결은 미확인.
- 재현: `python3 -m pytest -q tests/test_oauth.py`

---

## 이번 작업 (디스패치 테스트 2, 2026-12-04)
- 요청: PR #9(User-Agent 수정, main 3564fff) 뒤 라이브 Tachikoma 디스패치 테스트. 위 한 줄(`Dispatch test 2 2026-12-04`)만 추가.
- 변경 파일: `README_CLAUDE.md`만. 코드·테스트·Docker·compose·`.env.example` 변경 없음.
- 테스트: `python3 -m pytest -q` → 54 passed.
- 훅이 Cloudflare를 통과했는지는 이 작업에서 확인 못함(미확인).

---
## 이번 작업 (훅 POST User-Agent, 2026-12-04)
- 원인(요청서 기준): urllib 기본 UA `Python-urllib/3.x`를 Cloudflare가 403 / error code 1010으로 막음. 실제 라이브 호출은 이 작업에서 하지 않음(미확인).
- `synology/app/tachikoma.py`: 훅 POST에 `User-Agent: fixer-tachikoma/0.3`(상수 `USER_AGENT`) 추가. 메서드·URL·Bearer·JSON 키는 그대로.
- 실패 시 `dispatch_note` = `hook call failed: HTTPError 403`. 본문에 `error code: NNNN`이 있으면 ` (error code 1010)` 추가. 없으면 JSON `error` 값이 40자 이하·HTML 아님일 때만 추가. 본문은 8KB까지만 읽음. `_scrub`으로 비밀값 제거. 긴 HTML·Authorization은 쓰지 않음.
- 테스트(`tests/test_mcp_dispatch.py`, 가짜 훅 서버·가짜 토큰): UA가 고정값이고 `Python-urllib` 아님; 403+1010 본문 → note에 403, 1010; 코드 없는 403 → 정확히 `hook call failed: HTTPError 403`. `python3 -m pytest -q` → 54 passed.
- 변경 없음: docker-compose.yml, Dockerfile, `.env.example`, 페이로드 키, 인증.
- 실패한 테스트 task `b00a7f99...`는 escalated, 재사용 안 함.
- 다음: 머지 후 NAS 재빌드 필요(앱 코드 변경). `.env` 새 키 불필요. 라이브 확인은 새 task로(미확인).

---
## 이번 작업 (docs 한 줄 추가, 2026-12-04)
- 2026-12-04: container recreate for FIXER_DISPATCH=1 test
- 목적: main에 새 커밋을 만들어 NAS 작업 bot-update-fixer가 FIXER 컨테이너를 다시 만들게 함(요청 내용 기준. 실제 재생성 여부는 미확인).
- 변경 파일: `README_CLAUDE.md`만. 코드·테스트·Docker·compose·`.env.example` 변경 없음.
- 테스트: 변경 전 `python3 -m pytest -q` → 52 passed.

---
## 이번 작업 (.env.example 설명 주석 정리, 2026-12-04, LER-45)
- 변경 파일: `synology/.env.example`만. 키 이름·값 변경 없음(키+값 줄을 정렬해 전후 비교: 동일).
- 모든 키(24개) 바로 위에 설명 한 줄. 설명 없는 키 0개. 섹션 헤더(`# --- ... ---`) 추가, 헤더와 키 사이에 설명 줄 있음.
- `optional` 표기: DATA_HOST_DIR 외 23개 전부. DATA_HOST_DIR는 compose가 `:?`로 요구하므로 필수.
- 코드에서 읽지 않는 키는 `optional: unused in code (check before removing)`: WAKE_URL/KEY(+_COMPANY), HOOK_URL_COMPANY, HOOK_SECRET_COMPANY, GBRAIN_*, TELEGRAM_*, USAGE_ALERT_*. 이 키들은 config.py에서 읽기만 함.
- FIXER_ENABLED: config에서만 읽고 스케줄러는 no-op이라 그렇게 적음.
- 토큰(LUCY/LARA/MOTOKO): auth.py에서 빈 값은 무효 처리라 optional로 표기.
- 결정: `/workspace/jobs/env-example-descriptions.md`는 없었음(미확인). 요청서의 요구사항만 따름.
- 주석 처리된 예시 키(`# KEY=value`)는 원래 없었음.
- 테스트: `python3 -m pytest -q` → 52 passed.
- 재현: `git diff main -- synology/.env.example`

---
## 이번 작업 (MCP + Tachikoma 디스패처, v0.3.0, 2026-12-04)
- 이름: 앱 이름은 FIXER. Tachikoma는 앱 안의 디스패처(모듈 `tachikoma.py`, 로거 `fixer.tachikoma`). UI 제목·헤더, README, pyproject 설명에서 '타치코마' 제거.
- MCP: `synology/app/mcp.py`. `POST /mcp`, 직접 구현한 JSON-RPC(streamable HTTP의 JSON 응답 방식, SSE 없음, 외부 mcp 패키지 미사용). Bearer는 `/api/`와 같은 `agent_lanes` 사용. 토큰 없음/틀림 401. 다른 lane 도구 호출은 `isError:true` + `{"code":403}`.
- 도구: list_tasks(lane 생략 시 토큰이 쓸 수 있는 lane만), get_task, create_task, update_task(lane 변경 400), approve_plan, claim_task(lane당 running 1개, 같은 봇 재호출은 확인), report_result(done/failed; 이미 done/closed/archived면 409).
- DB: tasks에 열 추가(repo, prompt, job_id, dispatch_status, dispatched_at, dispatch_note, retry_count, claimed_by, pr_url, result_note). `schema.sql` + `db.init_db`가 옛 DB에 ALTER ADD COLUMN(멱등). HTTP API도 repo/prompt 허용.
- Tachikoma: 앱 lifespan에서 daemon 스레드 시작(15초 tick + create/update/approve 때 kick). 대상: status approved, 또는 new+triage now. `FIXER_DISPATCH=0`이면 훅 호출 없음, `dispatch_status=shadow`만 기록. `=1`이면 personal만 Lara 훅으로 POST(repo 없으면 blocked, FIXER_HOOK_SECRET 비면 호출 안 하고 키 이름만 로그). 슬롯 확보(running) → POST → job_id 저장. 실패 시 이전 상태로 복귀 + retry_count+1, 3회째 escalated. company는 스텁(`send_company`, dispatch_status=stubbed, 호출·job_id·running 없음).
- URL 기본값 `https://claude-hook.effortlesslab.com/hooks/run`(FIXER_HOOK_URL 비면). `.env.example`의 훅 키 주석 갱신(키 변경 없음).
- 테스트: `tests/test_mcp_dispatch.py` 새 21개(가짜 훅 HTTP 서버, 가짜 토큰만 사용). 루트에서 `python3 -m pytest -q` → 52 passed.
- 결정: 훅 POST는 stdlib urllib(httpx는 dev 전용). 실패 복귀 상태는 queued 대신 직전 상태(new/approved). 보고(report_result)는 done/closed/archived 외 어느 상태에서나 허용.
- 한계: 슬롯 확보 후 POST 사이에 프로세스가 죽으면 task가 running(job_id 없음)으로 남음(추정: 수동 정리 필요). 실제 runner·NAS 빌드는 미확인. 여러 워커 프로세스는 가정하지 않음(스레드 락은 프로세스 안에서만).
- 다음 단계: Motoko 어댑터(`send_company`), Lucy wake, 훅 job 상태 폴링, 의견 중계, 텔레그램, 구글 태스크. Cloudflare Access의 `/mcp` bypass는 이 PR 밖.
- NAS: 새 앱 코드이므로 재빌드 필요. `.env`: FIXER_HOOK_SECRET 설정, 실발송 때만 FIXER_DISPATCH=1.
- 재현: `pip install -e "synology[dev]" && python3 -m pytest -q`

---
## 이번 작업 (compose 구버전 호환, 2026-12-04)
- `synology/docker-compose.yml`: `env_file`을 짧은 형식 `- .env`로 변경(Synology Container Manager가 긴 형식 거부). `environment:` 블록 제거 → .env 값이 그대로 적용됨(FIXER_ENABLED=1 등).
- 기본값(127.0.0.1, 8830, /app-data, 0, 0)은 `synology/app/config.py` DEFAULTS에 이미 있고 키가 없거나 빈 값이면 적용됨. 코드 변경 없음. Dockerfile·volumes 그대로.
- `.env`는 이제 필수(없으면 compose 오류). README에 명시. `.env.example`의 기본값 있는 키에 "optional" 표기.
- NAS에서는 docker-compose.yml을 다시 복사하고 build를 다시 해야 함.

---

## 이번 작업 (패키지 폴더 이름 변경, 2026-12-04)
- `synology/fixer/` → `synology/app/` (git mv). 기능·API·UI 변경 없음.
- import `fixer` → `app`, uvicorn `app.app:app`, `python -m app`. pyproject: packages/package-data=`app`, 콘솔 스크립트 `fixer = app.cli:main` (이름·배포명 `fixer` 유지).
- Dockerfile: `COPY app ./app`. compose, .env.example, 환경 키, fixer.db, 포트는 그대로.
- tests/test_fixer.py: `synology/app/__init__.py` 존재, `synology/fixer/` 없음 검사 추가. README 경로 갱신.
- 확인: 루트에서 `python3 -m pytest -q` 31 passed. docker 없음, 이미지 빌드는 미확인.
- 주의: 옛 `pip install -e` 환경은 `pip install -e "synology[dev]"` 재실행 필요 (추정).
- 재현: `pip install -e "synology[dev]" && python3 -m pytest -q`

---
# 이전 작업 기록
## 이번 작업 (작업 API + 웹 UI, v0.2.0, 2026-12-04)
- SQLite: `{FIXER_DATA_DIR}/fixer.db`. 폴더 자동 생성, 스키마(`synology/app/schema.sql`)는 서버 시작(lifespan)과 첫 연결 때 적용. import만으로는 파일을 만들지 않음.
- 스키마: `tasks`(실사용) + `queue`/`locks`/`opinions`(미사용 자리). 삭제 API·버튼 없음.
- 모듈: `db.py`(규칙), `auth.py`(Bearer, hmac.compare_digest, 빈 값 무효), `api.py`(/api/tasks...), `ui.py`+`templates/`(한국어 HTML, 폰 폭), `icons.py`(Lucide SVG 인라인, `data-lucide`).
- 토큰: LUCY=양쪽, LARA=personal, MOTOKO=company. 없음/틀림 401, 다른 lane 403, lane 변경 400.
- triage: later→held, prep→prep, now→new. new/held/prep일 때만 상태 변경. 승인은 prep에서만(아니면 409).
- UI 경로: `/`, `/{lane}`, `/{lane}/new`, `/{lane}/tasks`(POST), `/{lane}/tasks/{id}`(GET/POST), `/{lane}/tasks/{id}/approve`. 다른 lane의 id는 404.
- 의존성 추가: jinja2, python-multipart. README 갱신.
- 건드리지 않음: compose, Dockerfile, .env.example(키 변경 없음), 스케줄러 스텁(여전히 no-op).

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

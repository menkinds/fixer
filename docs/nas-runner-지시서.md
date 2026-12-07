# 지시서 A — nas-runner: FIXER용 배포 실행 API (저장소 menkinds/nas-runner)

## 목적
FIXER가 자동 병합 뒤 `bot-update-*` DSM 작업을 실행하고 결과를 읽게 한다. 지금 nas-runner의 `/api/dsm/tasks/run`·`/result`는 웹 로그인(@login_required)만 받아서 FIXER가 부를 수 없다.

## 할 일
1. `synology/app/routes.py`에 Bearer 토큰 전용 엔드포인트 두 개를 추가한다. 웹 로그인 경로는 건드리지 않는다.
   - `POST /api/fixer/run`  body `{"name": "bot-update-xxx"}` → 기존 `svc.run(name)` 결과 그대로 (`started`/`queued`/`position`)
   - `GET  /api/fixer/result?name=bot-update-xxx` → 기존 `svc.result(name)` 결과 그대로 (`status`, `exit_code`, `finished_at`, `output_tail`)
2. 토큰: 새 env `NAS_RUNNER_FIXER_TOKEN`. 비어 있으면 두 엔드포인트 모두 404(기능 꺼짐). `hmac.compare_digest`로 비교, 틀리면 401.
3. 허용 이름은 `bot-update-` 로 시작하는 것만(`is_bot_task_name` 통과 + 접두사 검사). 그 외 400.
4. `output_tail`에서 토큰·비밀값처럼 보이는 문자열은 기존 마스킹 규칙이 있으면 그대로 적용한다.
5. `synology/.env.example`에 키 한 줄 설명과 함께 추가, README에 FIXER 연동 절 추가.

## 테스트
- 토큰 없음/틀림 → 401, env 비어 있음 → 404
- `bot-cleanup` 같은 다른 bot 작업 → 400
- 정상 이름 → 기존 svc 결과 그대로 (svc는 가짜로 대체)

## 완료 조건
테스트 통과, PR 생성. 머지·배포는 용용 확인 후.

---

# 지시서 B — FIXER: nas_runner.py를 실제 API에 맞추기 (저장소 menkinds/fixer, A가 머지된 뒤)

## 배경
`synology/app/nas_runner.py`는 존재하지 않는 API(`POST /tasks/{name}/run`, `GET /runs/{id}`)를 가정하고 있다. 실제는 지시서 A의 엔드포인트이며 **실행 id가 없고 작업 이름으로 결과를 본다.**

## 할 일
1. `start(task_name)`: `POST {URL}/api/fixer/run` body `{"name": task_name}`. 성공(started 또는 queued)이면 "실행 표식"을 돌려준다: `"{task_name}|{지금 UTC ISO}"`. automerge.py는 이 값을 `deploy_run`에 그대로 저장한다(변경 불필요).
2. `status(run)`: 표식을 나눠 `GET {URL}/api/fixer/result?name=...`.
   - `status` 가 `running`/`queued` → `running`
   - `finished` 이고 `finished_at` 이 표식 시각보다 뒤 → `exit_code == 0` 이면 `done`, 아니면 `failed`
   - `finished` 인데 `finished_at` 이 표식보다 앞(아직 이번 실행이 안 끝남) → `running`
   - note는 `output_tail` 마지막 300자
3. 409 "이미 실행 중/대기 중"은 실패가 아니라 시작된 것으로 본다(표식 반환).
4. 파일 머리 주석의 "Assumed API" 설명을 실제 API로 바꾼다. README·.env.example의 `FIXER_NAS_RUNNER_URL`(예: `http://127.0.0.1:<nas-runner 포트>`)·`FIXER_NAS_RUNNER_TOKEN`(= nas-runner의 `NAS_RUNNER_FIXER_TOKEN`) 설명 갱신.

## 테스트
가짜 nas-runner 서버로: 시작→running, 이번 실행 후 finished rc=0 → done, rc≠0 → failed, 이전 실행의 finished → running, 409 → 시작으로 처리, 401 → RunnerError.

## 완료 조건
전체 테스트 통과, PR 생성. NAS 적용은 용용이 .env 두 값을 넣고 FIXER 재시작.

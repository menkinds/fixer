# Lara 발굴 백로그 (2026-12-15)

| repo | 과제 수 | skipped |
|---|---|---|
| area-check | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| cBossard | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| debug | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| E-nk | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| fixer | 1 | no |
| freellmapi | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| garmin-claude | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| gbrain-nas | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| hotdog | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| macromium | 4 | no |
| meeting-minutes | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| nas-runner | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| pantry | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| parts | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| Rhino-model-compare | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| skills | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |
| studios | 0 | yes — clone 실패: `fatal: could not read Username for 'https://github.com': No such device or address` (비공개 저장소로 보임, 이 환경에 GitHub 인증 없음) |

제외(요청대로): nas-tasker(보관), Komelia·komga(포크), secret-tokens(열지 않음).

## 메모
- 점검한 곳은 clone 된 macromium과 이 저장소(fixer)뿐이다. 나머지 15개는 clone 실패로 점검하지 못했다. 과제 수가 목표(15~30)보다 적은 이유다.
- 이 환경에는 `node`가 없어 macromium 테스트를 돌리지 못했다.
- `gh`를 쓰지 않아 열린 PR 중복 확인을 못 했다. fixer는 `git ls-remote`로 PR 머리 목록만 봤다. macromium의 열린 PR은 확인 못 함. 등록 전에 Lucy가 중복을 확인해 주세요.
- FIXER MCP 도구가 이 세션에 없어 `create_task`를 부르지 못했다. 모든 과제는 `registered: no`.
- fixer 점검 결과: `.env.example` 키는 모두 위 줄 주석이 있고 ALL_KEYS와 일치(`DATA_HOST_DIR`, `APP_DATA_HOST_DIR`는 compose 전용). 목록 화면은 100개 페이지 처리됨. 앱 코드는 `synology/app/`. 규칙 위반은 못 찾음.

### T1. [macromium] CI에서 node 테스트를 돌리고 릴리스 전에 통과를 요구
- repo: menkinds/macromium
- priority: normal
- evidence: No CI workflow runs the tests. Only `.github/workflows/release.yml` exists (manual release).
- registered: no
- prompt:
  Goal: Run the existing tests in CI on every push and pull request. Block a release if the tests fail.

  Context: macromium is a Chromium MV3 extension. Tests are in `test/macro.test.js` (node:test). README_CLAUDE.md says to run `node --test test/macro.test.js` (pass the file, not the folder). The repository has only `.github/workflows/release.yml`.

  Files: `.github/workflows/ci.yml` (new), `.github/workflows/release.yml`, `README_CLAUDE.md`.

  Change:
  1. Create `ci.yml`. Trigger on `push` and `pull_request`. Use `actions/checkout@v5` and `actions/setup-node@v4` with Node 22. Run `node --test test/macro.test.js`.
  2. In `release.yml`, add a step before "Build zip" that runs the same test command. The release must fail if the tests fail.
  3. Do not change the extension code.

  Tests: Run `node --test test/macro.test.js` locally. Report the result. If Node is not installed, say so and report which part you could not run.

  Rules for this job:
  - Code lives in `synology/app/` (for repositories that have a synology app). Do not create a folder with the app name.
  - Use Lucide icons only.
  - Do not add an in-app update button.
  - List screens paginate every 100 items (server side, `?page=N`, Lucide chevrons). No infinite scroll.
  - Every `.env.example` key has a one-line comment above it. Optional keys say "optional".
  - Write the report in ASD-STE100 Simplified Technical English. Use short sentences and active voice.
  - Do not change file permission bits.

  ## 질문
  none

  Last step: Run /save. Update README_CLAUDE.md and add a session log.

### T2. [macromium] 건너뛴 탭도 진행 수에 넣어 '완료' 표시가 맞게 함
- repo: menkinds/macromium
- priority: normal
- evidence: background.js doClick: in the `onNotFound === 'skip'` path and the closed-tab path, `run.skipped += 1` runs but `run.done` does not change. popup.js renderCountdown shows done only when `run.done === run.total`.
- registered: no
- prompt:
  Goal: When a run ends and some tabs were skipped, the popup must still show a finished run.

  Problem: In `background.js` `doClick`, a skipped tab (target not found with `onNotFound: 'skip'`, or tab already closed) increases `run.skipped` but not `run.done`. At the end `finish()` logs "완료: 3/5" and the popup in `popup.js` `renderCountdown` shows "멈춤" instead of "완료". The progress bar never reaches 100%.

  Files: `background.js`, `popup.js`, `test/macro.test.js`.

  Change:
  1. In the skip paths of `doClick`, also add 1 to `run.done`. Keep `run.skipped` as is.
  2. Change the finish log text so it still shows the skipped count.
  3. In `popup.js`, show "완료" when the run is not running and `run.done >= run.total`.
  4. Do not change what happens to the tab (a skipped tab stays open).

  Tests: Add tests in `test/macro.test.js`: (a) 3 tabs, the target is missing in tab 2, `onNotFound: 'skip'`: at the end `done === total` and `skipped === 1`. (b) A tab that is already closed counts the same way. Update existing tests that check `done`. Run `node --test test/macro.test.js` and report the result.

  Rules for this job:
  - Code lives in `synology/app/` (for repositories that have a synology app). Do not create a folder with the app name.
  - Use Lucide icons only.
  - Do not add an in-app update button.
  - List screens paginate every 100 items (server side, `?page=N`, Lucide chevrons). No infinite scroll.
  - Every `.env.example` key has a one-line comment above it. Optional keys say "optional".
  - Write the report in ASD-STE100 Simplified Technical English. Use short sentences and active voice.
  - Do not change file permission bits.

  ## 질문
  none

  Last step: Run /save. Update README_CLAUDE.md and add a session log.

### T3. [macromium] 실행 중에 시작 메시지가 다시 오면 막기
- repo: menkinds/macromium
- priority: normal
- evidence: background.js start(): no check of the stored `run.running` flag before it resets the run.
- registered: no
- prompt:
  Goal: Do not start a second run while a run is active.

  Problem: `start(windowId, activeTabId)` in `background.js` does not read the stored run. A second `start` message (for example from a second popup, or a fast double click before the button state updates) clears the timers and replaces the run. The first run state is lost.

  Files: `background.js`, `test/macro.test.js`.

  Change:
  1. At the start of `start()`, call `getRun()`. If `run.running` is true, return `{ ok: false, error: '이미 실행 중입니다. 먼저 중지하세요.' }`. Do not clear timers or alarms in that case.
  2. Keep the normal start for a stopped or finished run.
  3. The popup already shows `error` with `showError`. Do not change the popup.

  Tests: Add tests in `test/macro.test.js`: (a) start twice: the second call returns `ok: false` and `run.startedAt` stays the same. (b) After `stop`, start works again. Run `node --test test/macro.test.js` and report the result.

  Rules for this job:
  - Code lives in `synology/app/` (for repositories that have a synology app). Do not create a folder with the app name.
  - Use Lucide icons only.
  - Do not add an in-app update button.
  - List screens paginate every 100 items (server side, `?page=N`, Lucide chevrons). No infinite scroll.
  - Every `.env.example` key has a one-line comment above it. Optional keys say "optional".
  - Write the report in ASD-STE100 Simplified Technical English. Use short sentences and active voice.
  - Do not change file permission bits.

  ## 질문
  none

  Last step: Run /save. Update README_CLAUDE.md and add a session log.

### T4. [macromium] README의 고정 v1.3.0 링크를 최신 릴리스 링크로 교체
- repo: menkinds/macromium
- priority: low
- evidence: README.md line 5 links to `releases/download/v1.3.0/macromium-v1.3.0.zip`. The link goes stale on the next release.
- registered: no
- prompt:
  Goal: Make the install link in README.md work for every release.

  Problem: `README.md` (step 1 of the install list) links to `https://github.com/menkinds/macromium/releases/download/v1.3.0/macromium-v1.3.0.zip`. After the next release the link points to an old version. The zip name contains the version, so `releases/latest/download/...` cannot work.

  Files: `README.md`, `README_KO.md` (check for the same link), `README_CLAUDE.md`.

  Change:
  1. Replace the fixed zip link with `https://github.com/menkinds/macromium/releases/latest`. Write the step text so the user opens the page and downloads the file `macromium-v<version>.zip` from Assets.
  2. Do the same in `README_KO.md` if it has a fixed version link.
  3. In `README_CLAUDE.md` section "주의사항", remove any note that tells the owner to update the README link by hand, if it exists. Do not delete other records.

  Tests: Run `grep -rn "download/v" README.md README_KO.md` and show that no fixed version link remains. Run `node --test test/macro.test.js` if Node is installed.

  Rules for this job:
  - Code lives in `synology/app/` (for repositories that have a synology app). Do not create a folder with the app name.
  - Use Lucide icons only.
  - Do not add an in-app update button.
  - List screens paginate every 100 items (server side, `?page=N`, Lucide chevrons). No infinite scroll.
  - Every `.env.example` key has a one-line comment above it. Optional keys say "optional".
  - Write the report in ASD-STE100 Simplified Technical English. Use short sentences and active voice.
  - Do not change file permission bits.

  ## 질문
  none

  Last step: Run /save. Update README_CLAUDE.md and add a session log.

### T5. [fixer] README_CLAUDE.md의 깨진 세션 기록 링크 수정
- repo: menkinds/fixer
- priority: low
- evidence: README_CLAUDE.md line 23 has `[[fixer-2026-12-14-ui-guard]]`. The file is `logs/sessions/2026-12-14-ui-guard.md` (no `fixer-` prefix).
- registered: no
- prompt:
  Goal: Fix a broken session-log link in `README_CLAUDE.md`. Add a test so links do not break again.

  Problem: `README_CLAUDE.md` line 23 links to `[[fixer-2026-12-14-ui-guard]]`. No such file exists in `logs/sessions/`. The real file is `logs/sessions/2026-12-14-ui-guard.md`. Check with: for each `[[name]]` in README_CLAUDE.md, test that `logs/sessions/<name>.md` exists.

  Files: `README_CLAUDE.md`, `tests/test_readme_links.py` (new).

  Change:
  1. Change the link text to `[[2026-12-14-ui-guard]]`. Do not rename the log file. Do not delete or shorten any record.
  2. Add `tests/test_readme_links.py`. It reads `README_CLAUDE.md`, finds all `[[name]]` links, and asserts that `logs/sessions/<name>.md` exists. List missing names in the assertion message. If other links are broken, fix them the same way (point to the real file) and list them in the report.
  3. Do not add a new `## ` section to README_CLAUDE.md.

  Tests: Run `pytest tests/test_readme_links.py` and then `pytest -q` in small groups. Report what ran.

  Rules for this job:
  - Code lives in `synology/app/` (for repositories that have a synology app). Do not create a folder with the app name.
  - Use Lucide icons only.
  - Do not add an in-app update button.
  - List screens paginate every 100 items (server side, `?page=N`, Lucide chevrons). No infinite scroll.
  - Every `.env.example` key has a one-line comment above it. Optional keys say "optional".
  - Write the report in ASD-STE100 Simplified Technical English. Use short sentences and active voice.
  - Do not change file permission bits.

  ## 질문
  none

  Last step: Run /save. Update README_CLAUDE.md and add a session log.

## 질문
- 비공개 저장소 15개(area-check, cBossard, debug, E-nk, freellmapi, garmin-claude, gbrain-nas, hotdog, meeting-minutes, nas-runner, pantry, parts, Rhino-model-compare, skills, studios)는 인증 없이 clone 할 수 없었다. 읽기 토큰을 환경에 주거나 파일 묶음을 주면 다시 돌릴 수 있나요? (토큰 범위 변경 제안이 아니라 이 작업용 읽기 권한 요청이다.)
- `README_CLAUDE.md`가 약 39KB(124줄)다. 길이 제한이 있다면 오래된 기록을 logs/sessions/로 옮기는 과제를 따로 만들까요?

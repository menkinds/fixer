# fixer 2026-12-17 CI 실패 병목

- 계기: parts PR #70이 CI 빨강(command-palette 높이 200px > 미리보기 180px)인 채 열려 있어 같은 저장소 작업이 waiting_repo로 멈춤.
- 원인(FIXER): 고치는 작업은 빨간 상태 2시간 뒤에야 생성. 고치는 세션은 gh가 막혀 CI 로그를 못 읽고 추정으로 고침. 고치는 작업 횟수 상한 없음.
- 변경: `automerge.py` CI_FIX_AFTER_HOURS 0.25, MAX_CI_FIX_TASKS 3(넘으면 루시 ci_stuck), STALL_ALERT_HOURS 1, 충돌 알림은 CONFLICT_WAKE_AFTER_HOURS 2로 분리. `github.failed_log()`가 실패 job 로그의 실패 줄만 뽑아 고치는 작업 프롬프트에 붙임(실패하면 빈 문자열).
- 테스트: tests/test_automerge.py 4개 추가, "너무 이름" 경우를 1h→0.1h로.

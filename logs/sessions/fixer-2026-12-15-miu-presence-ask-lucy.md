# fixer 2026-12-15 미우 접속 표시·ask_lucy 경로 수정

## 증상
- 질문함에 "열린 질문이 있는데 미우의 마지막 MCP 호출이 24시간이 넘었거나 없습니다" 경고. 미우는 방금 ask_lucy를 호출했는데도 뜸.
- 미우가 ask_lucy로 루시에게 올린 질문(30377f3b…)이 Hermes로 감 → Hermes가 뮤즈로 올림(07:36) → 미우 자신에게 돌아옴 → 30분 시간 초과로 겨우 루시에게.

## 원인
- 미우 OAuth 토큰의 agent 이름이 `miu`, role은 `muse`. `auth.mcp_caller`는 agent 이름이 `agents.BY_NAME`에 있을 때만 agent_seen을 갱신 → `muse` 행이 안 바뀜. `muse_status`는 `muse` 행만 봄.
- `mcp.ask_lucy`는 누가 묻든 `question_route.notify_asked`(Hermes 우선)로 보냄. #199 이후 Hermes가 올리면 뮤즈로 가므로 뮤즈 질문이 뮤즈로 돌아오는 순환.

## 수정
- `auth.py`: agent 이름이 모르는 이름이면 role이 고정 이름 역할(FIXED_NAME: hermes·muse·debug)일 때 role로 agent_seen 갱신.
- `mcp.py`: role이 muse인 ask_lucy는 `question_route.escalate(…, "muse")`로 바로 루시에게(문서함 기록 1건, 루시 웹훅 1회). 다른 토큰은 기존대로.
- 새 테스트 `tests/test_muse_named_miu.py` 3개. 수정 전 2개 실패, 수정 후 통과 확인.

## 같은 세션의 운영 처리 (코드 아님)
- parts PR #42(작업 555971a8) CI 실패 로그를 gh api `actions/jobs/{id}/logs`로 받아 작업 본문에 붙임. 실패: `tests/test_lucide.py::test_pager_pages_and_hash` 1건(두 job 동일, `#kind=icons&page=25` 새로 열면 1페이지가 그려짐).
- 원래 질문 920584…에 follow_up으로 답해 라라 후속 job 20261215-092148-6bff0b 시작. 중복 질문 30377f…는 close.
- 본문 메모 머리에 `[lara …]`로 찍힘: 이 세션의 FIXER MCP 토큰이 라라 토큰이라서(미확인 아님, 결과에 그렇게 나옴).

## 다음
- 라라 세션이 `gh run view --log-failed`를 못 쓰는 문제는 그대로. FIXER가 CI 실패 job 로그를 자동으로 작업 본문에 붙이는 기능은 별도 과제 후보.

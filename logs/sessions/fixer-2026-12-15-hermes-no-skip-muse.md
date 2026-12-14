# Hermes가 뮤즈를 건너뛰지 못하게 함 (2026-12-15)

- 문제: 질문 cbb8605b…이 Hermes→루시로 바로 갔음(`muse_sent_at` null). `escalate_to_lucy`가 Hermes 역할을 받기 때문.
- 변경: `synology/app/mcp.py` `_escalate` — Hermes가 `escalate_to_lucy`를 부르고 뮤즈가 준비됐으면(`question_route.muse_set_up()`) `question_route.escalate_to_muse`로 보냄(`muse_sent_at`·`route_to=muse`, 뮤즈 웹훅, 루시 웹훅 없음). 응답에 `message`("뮤즈에게 먼저 올리므로 뮤즈에게 보냈다"). note 필수는 그대로. 뮤즈 미설정이면 예전처럼 루시. 뮤즈 역할은 그대로 루시.
- 도구 설명: "Muse only. Hermes calls are sent to Muse first when Muse is set up."
- Hermes 지침: `deploy/hermes/SOUL.md`, `config.yaml` 웹훅 prompt, `README.md` — 답 못 하는 질문은 위험 항목도 모두 `escalate_to_muse`, 루시가 할지는 뮤즈가 정함.
- 테스트: tests/test_muse_chain.py 새 4개, tests/test_hermes.py 지침 테스트 수정. 세 파일 54개 통과.
- NAS에서 할 일: SOUL.md·config.yaml 복사 후 Hermes 재시작, FIXER 컨테이너 다시 만들기.

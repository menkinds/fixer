# 2026-12-12 질문 체인 Hermes -> Muse -> Lucy

- 질문마다 처리 단계(level: hermes/muse/lucy). `db.question_level`, `questions.muse_sent_at` 열 추가.
- 새 도구 `escalate_to_muse`(Hermes). `escalate_to_lucy`는 Hermes·Muse 모두 가능. note(짧은 이유) 필수, 문서함 기록 1건씩.
- 뮤즈 깨우기: `FIXER_MUSE_WEBHOOK_URL/SECRET`(루시 웹훅과 같은 JSON+Bearer, 3번 시도). 웹훅도 연결된 muse 에이전트도 없으면 뮤즈 단계를 건너뛰고 바로 루시.
- 시간 초과: `MUSE_ANSWER_TIMEOUT_MIN`(기본 30). `question_route.muse_timeout_pass`를 타치코마 tick에서 실행, actor tachikoma. 웹훅 실패도 루시로.
- 멱등: 루시로 가는 길은 모두 `db.hand_to_lucy`(조건부 UPDATE, 승자 1명) 뒤에만 루시 웹훅 호출.
- 에르메스 10분 시간 초과·무료 LLM 넘김은 이제 뮤즈 단계 먼저(미설정이면 루시).
- 질문함 '루시가 답할 질문'은 루시 단계만, 위에 루시/뮤즈/에르메스 필터(?level=). 열린 질문 개수도 이 기준.
- Hermes 쪽 deploy/hermes/config.yaml에 escalate_to_muse 추가.
- 테스트: tests/test_muse_chain.py 13개 통과. 관련 파일 일부 통과(test_fixer 16, 그 외 438개), 질문 관련 묶음 전체 재실행은 중단돼 못 함.

- 2026-12-12 (질문 체인 Hermes→Muse→Lucy): 질문에 처리 단계(hermes/muse/lucy), `escalate_to_muse`(Hermes)·`escalate_to_lucy`(Hermes·Muse, note 필수), 뮤즈 웹훅·30분 시간 초과·웹훅 실패 시 자동 루시, 루시 웹훅은 질문당 1번. 질문함 루시 탭은 루시 단계만+필터. 새 테스트 13개 통과, 전체 pytest는 끝까지 못 돌림. (logs/sessions/2026-12-12-question-chain.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`에 `FIXER_MUSE_WEBHOOK_URL`·`FIXER_MUSE_WEBHOOK_SECRET`(뮤즈를 웹훅으로 깨울 때만, 선택)·`MUSE_ANSWER_TIMEOUT_MIN`(선택, 기본 30) ② FIXER 컨테이너 다시 만들기(DB 열 자동 추가) ③ Hermes `data/config.yaml`의 MCP include에 `escalate_to_muse` 추가(`deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ④ 뮤즈는 OAuth로 연결(이름 muse).

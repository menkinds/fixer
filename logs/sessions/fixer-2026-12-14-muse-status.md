# 에르메스·미우 상태 (2026-12-14)

- hermes_status.fetch(): health와 sessions를 스레드 두 개로 동시에 요청, 전체 마감 `DEADLINE`=3초. 마감 안에 못 끝난 요청은 응답 없음으로 처리(down / sessions_state=error). 상태 이름은 그대로.
- 새 `muse_status.py`: 순수 함수 `compute_state`(정상·주의·경고)와 DB·환경만 읽는 `view()`. DB 오류는 "읽지 못했습니다"로 표시하고 예외 종류만 로그.
- 시간 초과 표식은 `question_route.MUSE_TIMEOUT_NOTE` 한 곳. 문서함 행 쓰기와 24시간 세기가 같은 상수를 씀.
- "미우가 답한 질문"은 `status='answered' AND route_to='muse'`(HERMES_ANSWERED와 같은 규칙). 컬럼 추가 없음.
- /hermes 제목·h1·헤더 라벨을 "에르메스·미우"로 바꿈(tests/test_header_nav.py 갱신). 질문함 미우 탭에 배지 한 줄과 /hermes 링크.
- 새 테스트 tests/test_muse_status.py 18개. 전체 pytest는 시간 제한(120초)으로 끝까지 못 돌림.

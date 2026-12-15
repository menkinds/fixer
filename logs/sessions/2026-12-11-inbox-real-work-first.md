# 2026-12-11 작업함: 실제 작업 먼저 (f4665ef6 2/3)
- `ui._inbox_page`: 인박스·답변·준비·진행·상위전달 중 첫 비어 있지 않은 구역만 열기(모두 비면 인박스). 보류·완료·종료는 닫힘(`page_<key>`가 있으면 열림). 구역 요약에 개수는 이미 있음.
- 위쪽 요약줄(`SUMMARY`): 진행중, 대기(인박스+답변 대기+준비·승인 합계), 상위 전달·실패, 보류, 완료·종료. 클릭하면 구역을 열고 스크롤(reduced-motion이면 즉시). 0개는 링크 아님.
- 빈 구역은 empty-state. 100개 서버 페이지, 레인 분리는 그대로.
- 결정: "대기"는 한 칩으로 합침(구역은 그대로 셋). 칩은 합계 중 첫 비어 있지 않은 구역으로 이동.
- 테스트: test_inbox_merged(6), test_gtasks_import, test_header_nav 통과. test_priority/paging/archived/theme는 시간 초과로 일부만 확인(실패 없음). 전체·브라우저 미확인.

- 2026-12-11 (작업함 실제 작업 먼저): 첫 비어 있지 않은 작업 구역만 열고, 위에 개수 요약줄(클릭 시 열고 스크롤) 추가. 새 테스트 3개 포함 inbox/gtasks/header 테스트 통과, 전체 pytest·브라우저 미확인. [[2026-12-11-inbox-real-work-first]] (logs/sessions/2026-12-11-inbox-real-work-first.md)

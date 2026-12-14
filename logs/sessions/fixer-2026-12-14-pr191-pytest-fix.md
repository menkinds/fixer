# PR #191 pytest 수정 (2026-12-14)
- 실패: `tests/test_repos_events_speed.py::test_events_101_two_pages_and_tag_chips` — 태그 줄 class가 `chips`에서 `chips hscroll`로 바뀌어 `class="chips"` 문자열 검사가 실패.
- 수정: 테스트 기대값을 `class="chips hscroll"`로 변경(PR의 의도된 변경). 앱 코드 변경 없음.
- 확인: 전체 pytest를 6묶음으로 나눠 실행(시간 제한), 894개 모두 통과. 브라우저 미확인.

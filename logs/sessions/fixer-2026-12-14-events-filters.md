# 문서함 필터·라벨 (2026-12-14)
- /events에 kind·result·actor·q 필터 추가(모두 SQL). q는 %, _ 를 ESCAPE로 글자 그대로 비교, 100자 제한.
- `events.KIND_LABEL`·`RESULT_LABEL`로 한글 라벨·아이콘·결과 배지(성공/실패/건너뜀/정보). 알 수 없는 kind는 원문+scroll-text.
- 빈 화면은 질문함과 같은 empty-state. 필터 폼은 role="search", 지우기 링크는 필터가 있을 때만.
- 인덱스: 50000건 합성 표에서 kind·result 필터가 `SCAN e` → `SEARCH ... USING INDEX`로 바뀌어 idx_events_kind(kind,id), idx_events_result(result,id) 추가.
- 새 테스트 tests/test_events_filters.py. 전체 pytest는 시간 제한으로 못 끝냄(관련 57개 통과).

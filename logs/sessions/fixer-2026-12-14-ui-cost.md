# 2026-12-14 화면 비용 줄이기
- 배지: `db.count_open_badge(lane)`가 COUNT(*) 3개로 센다(질문 + 용용 질문 + 주인 결정 작업). 옛 Python 계산과 같은 값(테스트에 옛 로직 보관).
- 작업함: `db.page_tasks(..., light=True)`는 prompt·sent_prompt·body·job_result·result_note·extra_prs를 읽지 않는다(키는 None). `_row`는 없는 열을 허용. 카드가 쓰는 필드는 모두 포함.
- 질문함 개수 함수 3개는 이미 SELECT COUNT(*)라 바꾸지 않음.
- 인덱스 `(lane, status, created_at)`: 5000건 EXPLAIN QUERY PLAN에서 쓰이긴 하지만 `USE TEMP B-TREE FOR ORDER BY`가 그대로라(status IN 목록) 이득이 없어 추가하지 않음.
- 측정(작업 30개, 프롬프트 8k+20k자, 10구역 호출): 문 수 20→20(같음), 구역당 반환 JSON 약 876KB→21KB. 배지 SQL 문 3개, 모두 COUNT(옛 코드는 같은 3문이 전체 행을 읽음).

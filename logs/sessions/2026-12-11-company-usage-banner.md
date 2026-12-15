# 2026-12-11 회사 탭 사용량 배너 (f4665ef6 3/3)

- `ui._company_usage_view()`: 모토코(`agent_usage`, motoko) 최신 기록만 읽음. 없으면 "회사 사용량 기록 없음". 개인(Lara) 데이터는 읽지 않음.
- `lane.html`: `company_usage`가 있으면 gauge 아이콘과 함께 한 줄 배너. 개인 배너는 그대로.
- 테스트: tests/test_usage.py 새 2개(회사 배너, 개인 숫자 안 나옴), `test_page_usage_line`은 회사 쪽 기대값을 "기록 없음 배너"로 바꿈. test_usage.py 전체(18) 통과.
- 안 한 것: 전체 pytest, 브라우저 확인. 새 아이콘·.env 키 없음.
- 결정: 전체 탭(l 없음)은 예전 그대로 개인 배너 유지.

- 2026-12-11 (회사 탭 사용량 배너): 회사 탭에 모토코 기록만으로 배너, 없으면 "회사 사용량 기록 없음", 개인 숫자 안 나옴. test_usage.py 18개 통과, 전체 pytest·브라우저 미확인. main 이미 최신. [[2026-12-11-company-usage-banner]]

# 홈 흐름도 아래 범례·상태 블록 제거 (2026-12-17)
- home.html: #fresh-legend, #badge-legend, #flow-note와 apply(d)의 flow-note 두 줄 삭제.
- base.html: .flegend 계열·#flow-note CSS 삭제, safe-area padding 규칙은 유지(주석만 수정).
- /flow.json 필드와 노드 신선도·배지·툴팁·모달은 그대로.
- 테스트: test_home_phone·test_freshness 단언 수정, 새 테스트 추가(블록 부재, 스크립트가 없는 id를 참조하지 않음, flow.json 필드). 관련 45개 통과. 전체 스위트는 시간 문제로 못 돌림.

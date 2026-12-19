# 모바일 헤더 한 줄 (2026-12-19)
- base.html 440px 이하 CSS: .hnav의 flex:1 0 100% 제거, header·.hnav nowrap, 360px 미만은 header overflow-x:auto(스크롤바 숨김).
- 폭 계산(360px): 패딩 12 + 로고 약 61 + 버튼 9×30=270 + 구분선 5 = 약 348 → 딱 맞음. 아이콘 17px, 높이 40px.
- 툴팁: 모바일에서만 header overflow가 걸려 잘릴 수 있음(터치는 tip-open). 데스크톱(>440px)은 overflow 없음, 그대로.
- tests/test_header_mobile_one_row.py 추가. 브라우저 미확인.

# 2026-12-17 라라 회전 호·폰 앱 4개

- 라라 노드 오른쪽 위 분홍 숫자(lara-run)를 없애고, 노드 둘레(반지름 +7)에 실행 중 작업 수만큼 회전 호(최대 6)를 그림. 서버가 1~6개 변형 그룹(`g.larc[data-n]`)을 그리고 `.on`인 것만 표시, home.html apply(d)가 클래스만 바꿈.
- 접근성: 라라 노드 title·aria-label에 "실행 중 작업 N개"(0이면 없음), 호는 aria-hidden·pointer-events:none, reduced-motion에서는 회전만 멈춤.
- 폰 앱 칩 APPS_SHOW["phone"] 8→4.
- 테스트: test_home_phone.py 갱신·추가, test_flow.py 배지 단언 변경. 브라우저 확인 없음.

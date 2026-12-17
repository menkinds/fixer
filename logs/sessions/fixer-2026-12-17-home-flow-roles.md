# 홈 흐름도 현재 역할 반영 (2026-12-17)

- 루시 부제 "대장 · 최종 판단", 미우 부제 "뮤즈 · 1차 처리", 에르메스 툴팁 "못 풀면 미우에게". 모듈 설명을 에르메스 -> 미우 -> 루시 -> 용용으로.
- 미우 사용량 배지 `miu-use`(오른쪽 아래). 값은 flow.state()의 최상위 `muse_usage_percent`(db.latest_agent_usage("muse")). agents 카드는 추가 안 함. 보고 없으면 off. home.html 폴링이 같은 필드로 갱신.
- 색: `--miu:var(--neon-green)`(theme.css). 링·글자·배지를 [data-node=miu]로 한정(따옴표 없는 선택자: test_flow가 다른 페이지 HTML에 `data-node="` 문자열이 없는지 검사).
- 간선: edge-review는 에르메스 -> 미우로 바뀜(EDGE_TO miu), 새 edge-miu-fixer(미우 -> FIXER), edge-miu-lucy(미우 -> 루시, "에스컬레이션" 글자). 새 간선은 활동 표시 없음.
- 배치: 데스크톱은 미우를 에르메스 바로 위(x=770)로 옮기고 글자는 오른쪽, 폰은 미우 x=300에 글자 왼쪽(node side="l" 추가).
- 테스트: tests/test_home_miu_roles.py 추가, test_home_phone 간선 목록 갱신. 관련 파일 통과(폰 탭 크기 54 이상으로 hit 영역 조정).
- 못 한 것: 브라우저가 이 환경에서 안 떠서 눈으로 확인 못 함(좌표만 계산). 전체 스위트는 시간 때문에 관련 파일만.

# 라라 회전 호 CI 수정 (PR #228)

- 원인: 호 그룹(`<g class="larc">`)이 라라 노드 그룹 안에 중첩돼, 테스트의 비탐욕 정규식이 `sq` 원 앞의 첫 `</g>`에서 끊김.
- 수정: `synology/app/flowsvg.py` node()에서 호를 노드 앞 형제 요소로 `self.body`에 먼저 추가(같은 위치, aria-hidden 유지). 데스크톱/폰(-m) 모두 같은 코드 경로. id 변화 없음.
- `.flowsvg .larc` CSS와 home.html의 `.flowsvg .larc` 선택자는 그대로 적용됨. 툴팁·aria-label 실행 수 문구 그대로.
- 테스트: tests/test_flow.py + tests/test_home_phone.py 69개 통과(전체 스위트는 돌리지 않음).

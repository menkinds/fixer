# 홈 흐름도 하단에 CI·머지·메인 CI 추가 (2026-12-18)

요청(용용): "CI랑 다른 빠진 단계있으면 넣어줘". 순서: GitHub → 앱 → PR → CI → 머지 → 배포 → 메인 CI.

## 한 일
- `flowsvg.py`: PIPE 표로 다섯 노드(pr, ci, merge, deploy, mainci)를 앱 패널 아래 한 줄에 배치(데스크톱 x=230+130i, 폰 x=52+76i, 크기 56/40). 간선 `edge-pr-ci`, `edge-ci-merge`, `edge-merge-deploy`, `edge-deploy-mainci` 추가, `edge-pr-deploy` 삭제. `edge-app-pr`은 패널 아래에서 PR로 내려감(폰은 꺾임). `.dbar`는 `edge-merge-deploy`를 따라가며 데스크톱에만 있음(폰은 라벨과 겹쳐 기존대로 없음).
- `flow.py`: `_counts()`가 task_pipeline의 stage·ci/merge/deploy/main_ci 결과·updated_at을 읽음(GitHub 호출 없음). `pipe_edges`, `pipe_errors`, `EDGE_TO`, `MERGE_SECONDS=120`.
- `icons.py`: Lucide `flask-conical`(CI), `shield-check`(메인 CI) 추가. 머지는 기존 `git-merge`.
- `home.html` 폴링 스크립트: dbar가 `edge-merge-deploy`를 봄.

## 판단
- `edge-ci-merge`: ci_wait+green 상태가 짧아, merge_result='merged'이고 updated_at이 120초 안이면 함께 켬(병합 시각 컬럼이 없어 updated_at 근사).
- 빨강: 모든 파이프라인 빨강은 updated_at이 ERROR_SECONDS(1시간) 안일 때만. ci는 done/closed/handed_off 행 제외.
- `/flow.json`에 새 필드 없음(기존 active_edges·error_nodes만).

## 테스트
tests/test_flow.py, test_home_phone.py, test_flow_edges.py 갱신 + 새 테스트(노드·간선, 단계별 활성, 빨강, 겹침 없음). 

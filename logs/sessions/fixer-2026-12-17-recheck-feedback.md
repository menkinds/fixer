# 2026-12-17 "지금 다시 확인" 결과 표시

- 문제: waiting_repo 작업의 버튼을 눌러도 화면이 같아 안 되는 것처럼 보임(결과 없이 303).
- 변경: `automerge.recheck()`가 sent/released/waiting/failed를 돌려줌(앞 작업 행을 GitHub 실시간으로 advance, review 포함, 그 뒤 run_pass 1회). `ui.recheck()`가 msg 코드(recheck_sent/held/wait/failed)로 리다이렉트, 작업 화면이 앞 작업 제목·단계(WAIT_STAGE)·"늦어도" 시각 또는 _held() 이유를 보여줌. 예외는 failed 메시지, 500 없음.
- 3번(타치코마 15초 루프에서 process_all) 하지 않음: 열린 행마다 GitHub API를 15초마다 부르게 돼 요청 한도 부담이 크고, process_all은 알림·수정 작업 생성·일일 경고 같은 부작용 경로(_lock 안)를 15초마다 돌려 run_pass(_pass_lock)와 잠금 순서가 얽힐 수 있음. 버튼이 같은 확인을 즉시 해 줌.
- 테스트: tests/test_automerge.py에 4개 추가(green→sent, 진행 중→still waiting, 예외→실패 메시지, 폼 중첩 없음). test_automerge 96개, ui/task/readme/fix_chain/msg/dispatch 필터 230개 통과. 전체 스위트는 시간 제한으로 끝까지 못 돌림.

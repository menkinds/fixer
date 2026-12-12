# 아바타 merge (2026-12-12)

- `origin/claude/hook-20261211-093852-54e2f1`를 main에서 만든 브랜치에 merge.
- 충돌: home.html 빈 카드(main 구조 + `gic()` 사진), base.html CSS(main 카드 CSS + `.gic.av` 3줄), README_CLAUDE.md(두 기록 모두 유지).
- 사진 없는 에이전트는 로봇 아이콘. lane 분리 코드는 건드리지 않음.
- 테스트: tests/test_avatars.py 3개 통과. 전체 pytest는 로그 /tmp/pytest_full.log로 돌림.

# 아바타 merge (2026-12-12)

- `origin/claude/hook-20261211-093852-54e2f1`를 main에서 만든 브랜치에 merge.
- 충돌: home.html 빈 카드(main 구조 + `gic()` 사진), base.html CSS(main 카드 CSS + `.gic.av` 3줄), README_CLAUDE.md(두 기록 모두 유지).
- 사진 없는 에이전트는 로봇 아이콘. lane 분리 코드는 건드리지 않음.
- 테스트: tests/test_avatars.py 3개 통과. 전체 pytest는 로그 /tmp/pytest_full.log로 돌림.

- 2026-12-12 (아바타를 main에 합침): PR #144 아바타 브랜치를 main에 merge, 충돌 3개(README·base.html·home.html) 해결. 에이전트 표·역할·스켈레톤은 main 그대로, 사진(`gic` 매크로)을 카드와 빈 카드에 얹음. PNG 8개 그대로. `tests/test_avatars.py` 3개 통과, 전체 pytest는 아래 PR에 결과 적음, 브라우저 표시 미확인. (logs/sessions/2026-12-12-avatars-merge.md)

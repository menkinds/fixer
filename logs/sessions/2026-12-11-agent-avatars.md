# 2026-12-11 에이전트 아바타 사진
- 새 `synology/app/avatars.py`: 에이전트 id → `static/avatars/*.png` 표 한 곳 (lucy, talia, kiwi, rebecca, bato→batou.png, motoko, tachikoma, v). 없는 에이전트(라라 등)는 로봇 아이콘 그대로.
- `flowsvg.node`: `agent` id로 표를 찾아 로봇 아이콘 위에 둥근 `<image>`(clip 원, 링은 보임)를 얹음. 로드 실패 시 `onerror`로 image 제거 → 로봇 아이콘.
- `home.html` 카드: `gic` 매크로가 `<img alt=이름 loading=lazy>` 렌더(실패 시 제거). `base.html`에 `.gic.av` 둥근 스타일.
- 타치코마·V·루시도 같은 경로로 표시. 레인 분리 코드는 건드리지 않음.
- 테스트: tests/test_avatars.py 3개.
- 결정: 바토 id는 앱이 쓰는 `bato`, 파일은 `batou.png`. 타치코마 카드 아이콘은 사진이 있으면 사진.

- 2026-12-11 (에이전트 아바타): 흐름도 노드와 카드에 에이전트 사진(루시·탈리아·키위·레베카·바토·모토코·타치코마·V), 없으면 로봇 아이콘, 로드 실패 시 아이콘. 새 테스트 3개 통과. 브라우저 확인은 못 함. (logs/sessions/2026-12-11-agent-avatars.md)

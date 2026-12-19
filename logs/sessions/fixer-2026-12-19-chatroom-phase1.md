# 2026-12-19 대화방 1/5: 스키마·WAL·MCP 5개·/chat 화면

- 새 파일: synology/app/chat.py, templates/chat.html, templates/chat_thread.html, tests/test_chat.py, tests/test_chat_ui.py
- 바뀜: db.py(_open: 모든 연결에 WAL·busy_timeout 5000, :memory:는 memory 그대로), schema.sql(chat_* 5표+색인), agents.py(CHAT_TOOLS를 hermes·muse·kiwi에), mcp.py(도구 5개, _run에서 chat.call), ui.py(/chat 라우트 5개, /{lane}보다 앞), icons.py·base.html(대화방 탭, 모바일 아이콘 28px·패딩 3px로 10개가 360px에 들어감), deploy/hermes/config.yaml(include 목록), test_header_nav.py(10칸)
- 보낸이는 토큰 역할에서 정함(lucy·miu·kiwi·hermes). 루시는 두 레인 토큰만, 그 외 역할·회사 토큰은 403. 읽기 범위 토큰은 chat 도구가 oauth.READ_TOOLS에 없어 막힘.
- 웹훅·wake 기록·턴 한도는 안 함(카운터만 맞춤). chat_wakes·chat_decisions는 표만.
- 테스트: 전체 1040개 중 처음 test_hermes 배포 설정 1건이 실패해 고침 후 24개 통과. test_flow slow_gbrain 0.3초 제한은 병렬 부하에서만 흔들리고 단독 통과. 브라우저 미확인.

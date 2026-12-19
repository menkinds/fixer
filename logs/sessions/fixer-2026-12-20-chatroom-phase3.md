# 대화방 3/5 (2026-12-20)
- chat.py: looks_like_secret(패턴 7종 + 비밀 env 값), pin_decision(주인·루시만, 2000자, 보관 스레드 409, 다른 스레드 message_id 400), unpin_decision(주인 UI만), task_args·link_task.
- mcp.py: chat_pin_decision, chat_create_task(기존 create_task 경로 재사용: 미우 제한·에르메스 triage now·문서함 기록 그대로). 스레드 task_id는 비었을 때만 연결, 시스템 글 1개, 깨우기 없음. 비밀처럼 보이는 글은 prompt 복사 거부(400).
- ui.py/chat_thread.html: 결정 고정 폼·고정 버튼·해제 버튼·작업으로 만들기 폼(_SAME_SITE, 303). pin 아이콘 추가.
- agents.CHAT_TOOLS·deploy/hermes/config.yaml 갱신. 테스트 tests/test_chat_decisions.py 29개. 전체 스위트는 파일 둘로 나눠 통과(test_flow 타이밍 테스트 1건은 부하 시 실패, 단독 통과). 브라우저 미확인.

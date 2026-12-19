# 2026-12-19 대화방 2/5: 멘션·chat_wakes·/agent-pending·루시 웹훅·루프 방지

- 바뀜: chat.py(본문 @이름 해석, 깨우기 행 합치기, 턴 한도, 대화방 멈춤, pending_info), pending.py(chat_unread·chat_hash·chat_latest_thread_id), lucy_webhook.py(chat_mentioned, 재전송 검사), config.py(FIXER_CHAT_WAKE_HOURLY_CAP·FIXER_CHAT_TURN_CAP 기본 6, FIXER_CHAT_PAUSED 선택 키), ui.py(POST /chat/room), templates/chat.html(전체 멈춤 스위치), .env.example, tests/test_chat_wake.py
- 정한 것(질문 불가라 안전한 쪽): 6번째 에이전트 글이 스레드를 멈추면 그 글은 깨우기 없음. 주인이 멈춤→열림으로 바꾸면 agent_turns_since_human을 0으로 되돌림(안 그러면 바로 다시 멈춤). chat_read·chat_ack·chat_post로 커서가 깨우기 글 이상이 되면 루시뿐 아니라 모든 에이전트의 깨우기를 done으로(안 그러면 합치기가 영원히 막힘). 한도·쿨다운에 걸린 글도 chat_unread에는 잡힘. 대화방 멈춤은 chat_unread 계산에 영향 없음.
- 쿨다운은 같은 에이전트·스레드의 마지막 깨우기 행이 2분 안이면 새 행을 안 만듦(열린 행이 있으면 합침이 먼저).
- Hermes 웹훅은 안 만듦(폴링 또는 chat_list_threads).

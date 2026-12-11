# 홈 에이전트 목록 중복·잘못된 항목 정리 (2026-12-11)

## 이름이 어디서 오는지
- 고정 노드: `flowsvg.FIXED_PERSONAL`(lara, V, talia, kiwi, rebecca)·`FIXED_COMPANY`(motoko, bato).
- 나머지: GBrain `/api/agents`의 토큰 하나당 이름 하나(`flow._gbrain_list`). 실패하면 FALLBACK.
- DB: `agent_seen`, `agent_usage`, `questions.agent`, `events.actor`, `task_revisions.actor`, `tasks.claimed_by`, `lucy_events.claimed_by`.
- 코드에 claudia·kusanagi 이름은 이미 없었음(라라·모토코로 되어 있음). 옛 이름은 GBrain 토큰과 DB 값에만 남을 수 있음.

## 바꾼 것
- `flow.py`: `LEGACY`(claudia·kusanagi·codex·Valerie → 현재 id, 경계에서만, 사용 시 한 번 경고), `canon()`(대소문자 무시), `group_of()`(GBrain group). 같은 에이전트의 토큰이 여럿이면 카드 하나로 합침(최신 접속 사용).
- `flowsvg.py`: Codex 고정 노드 → V, 쿠사나기 제거. GBrain group대로 패널 배치(회사 → 회사 패널, 알 수 없음 → 개인). lara·motoko는 레인에 고정. lucy·tachikoma는 일꾼 노드로 안 나옴. runner·pantry·krista는 주인 결정(3)대로 그대로 둠.
- `db.migrate_agent_names()`: init_db에서 매번 실행, 여러 번 돌려도 같음. agent_seen은 합치며 가장 새 시각, 나머지 표는 행을 모두 유지.
- 테스트: test_flow.py에 병합·전환 전후·마이그레이션 테스트 추가, 쿠사나기·Codex 기대 수정.

## 확인
- tests/test_flow.py(51), test_freshness.py, test_home_phone.py 통과. 브라우저 확인 못 함.

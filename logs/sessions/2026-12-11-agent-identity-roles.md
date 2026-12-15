# 2026-12-11 에이전트 신원·권한 표 (lucy / muse / hermes)

## 예전 토큰·레인 코드 요약
- `auth.py`: 토큰 env 이름 → (레인, 에이전트 이름) 표. `FIXER_LUCY_TOKEN`=두 레인, `LARA`=personal, `MOTOKO`=company, `HERMES`=personal(/mcp 전용).
- `mcp_caller`가 토큰으로 role(에이전트 이름)을 찾음. OAuth 토큰은 role 없음(루시와 같은 레인).
- 권한 검사는 `mcp.py`에 흩어져 있었음: Hermes만 `HERMES_TOOLS` 허용 목록 + `_hermes_call`, 나머지 토큰은 레인만 확인, 일부 도구는 "두 레인 토큰"(=루시)만 허용. actor는 `_actor(lanes)`(레인으로 추측)라 대부분 "lucy".

## 바뀐 것
- 새 `synology/app/agents.py`: 에이전트 표 한 곳(이름, 토큰 env 키, 레인, 허용 도구, mcp_only, 작업 생성 기록 여부). 도구 목록은 `HERMES_TOOLS`·`MUSE_TOOLS`만 고치면 됨.
- `auth.py`는 이 표에서 `AGENT_NAME/AGENT_LANES/MCP_ONLY`를 만듦. 빈 env는 예전처럼 어떤 토큰과도 안 맞아 그 에이전트는 꺼짐.
- `mcp.py`: `call_tool`이 먼저 `agents.allowed(role, tool)` 확인, 아니면 403 `agent <이름> is not allowed to call tool <도구>`(토큰 값 없음). `tools/list`도 같은 표로 거름. 실제 실행은 `_run(…, actor, role)`이고 actor는 토큰에서 나온 에이전트 이름. report_event·append_note·answer_question·create_task(문서함 기록)·ask_lucy·ask_owner가 이를 씀. 요청의 `agent` 인자로 다른 이름을 못 씀(hermes/muse).
- 새 도구 `append_note(id, note)`: 본문 끝에 `[에이전트 날짜]` 머리말로 추가.
- muse: hermes 도구 + close_task, ask_lucy, update_task(body·replace_body_confirm 보내면 403). hermes는 예전 권한(create_task, answer_question, escalate_to_lucy)을 유지하고 읽기 도구·claim_event·append_note가 늘었음.
- claim_event: lara/motoko 토큰만 막고 hermes·muse·루시는 가능(actor도 토큰 이름).
- `.env.example`에 `FIXER_MUSE_TOKEN`(선택), `config.py` 비밀 목록에 추가. `deploy/hermes/config.yaml` include 목록을 표와 맞춤.
- 문서함(`events.html`): 에이전트 이름 앞에 Lucide `bot` 아이콘.
- 테스트 `tests/test_agents.py`.

## 안 한 것 / 판단
- 체인(Tachikoma→Hermes→Muse→Lucy) 로직은 안 만듦.
- 작업에 created_by 열이 없어 작업 생성자는 문서함 기록(actor)으로 남김(스키마 변경 없음).
- muse 레인은 personal만(hermes와 같게). 회사 레인은 주인이 정할 것.

- 2026-12-11 (에이전트 신원·권한 표): 새 `agents.py` 표(lucy·lara·motoko·hermes·muse: 토큰 env, 레인, 허용 도구) 한 곳. MCP 호출마다 토큰으로 에이전트를 찾고 허용 안 된 도구는 403(`agent X is not allowed to call tool Y`), actor는 토큰에서 자동. 새 도구 append_note, muse 역할, 문서함에 actor 아이콘. 체인 로직은 아직 없음. (logs/sessions/2026-12-11-agent-identity-roles.md)
  - **용진이 NAS에서 할 일**: ① Muse 토큰 값을 직접 새로 만들기(다른 토큰과 겹치지 않게, 길고 무작위) ② FIXER `.env`에 `FIXER_MUSE_TOKEN=<값>` 넣기(비워 두면 Muse 꺼짐) ③ FIXER 컨테이너 다시 만들기(.env는 재생성해야 반영) ④ Hermes `data/config.yaml`의 MCP include 목록에 get_task_history, get_attachment, claim_event, append_note 추가(저장소 `deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ⑤ Muse 쪽 MCP 설정에 같은 토큰을 Bearer로. 토큰 값은 어디에도 커밋하지 말 것.

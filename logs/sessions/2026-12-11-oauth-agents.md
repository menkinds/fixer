# 2026-12-11 FIXER MCP 에이전트를 OAuth 승인 화면으로 연결

## 한 일
- 기존 `oauth.py`(등록·승인·토큰, 모든 에이전트가 루시 권한)를 에이전트 단위로 확장. 승인 화면에서 소유자가 에이전트 이름, 역할(`agents.AGENTS` 표), lane(personal 기본 체크, company는 직접 체크), 읽기/쓰기를 고름.
- 소유자만 승인: Access 이메일이 `FIXER_OAUTH_ALLOWED_EMAILS`에 있어야 함. **비어 있으면 아무도 승인 못 함**(전에는 로그인한 누구나). 승인·거절 POST와 /agents 해지는 Origin 검사.
- 토큰: 액세스 24시간(`fxo_`), 리프레시 90일(`fxr_`, 쓸 때마다 새로 바뀜), `POST /oauth/revoke`(RFC 7009), 메타데이터에 revocation_endpoint·refresh_token 추가. DB엔 해시만. 로그에 값 없음.
- 같은 권한 체계: `auth.mcp_caller`가 (lanes, scope, role, actor)를 돌려주고 `mcp.call_tool`이 `agents.allowed(role, tool)`로 403. actor는 토큰의 이름(hermes 역할도 더 이상 "hermes"로 고정되지 않고 토큰 이름). 새 권한 표 없음.
- 이름 규칙: 소문자 시작 2~30자. lucy·lara·motoko·hermes·muse는 같은 이름의 역할로만. 예약어(owner, tachikoma 등) 불가.
- 옛 OAuth 토큰(역할 없음)은 이전처럼 루시·두 lane으로 계속 동작.
- `/agents` 소유자 화면(이름·역할·lane·권한·앱·마지막 사용, 해지 버튼, lucide 아이콘, 100개씩 `?page=N`), 옛 .env 토큰으로 켜진 에이전트 이름만 표시. 저장소 설정 화면에서 링크.
- `FIXER_MUSE_TOKEN` 제거(config·.env.example·agents 표 token_env=None). LUCY/LARA/MOTOKO/HERMES 토큰은 legacy로 그대로 동작, .env.example에 legacy 표시.
- DB: oauth_codes·oauth_tokens에 열 추가(시작 때 자동 ALTER).

## 확인
- 새 tests/test_oauth_agents.py(12), test_oauth.py·test_agents.py 수정, 전체 pytest 통과(두 번에 나눠 돌림: 374 + 297 + oauth/agents 관련).
- 브라우저로 승인 화면·/agents 보기는 못 함(HTML 테스트만).

## 못 한 것·질문
- menkinds/studios 코드는 이 폴더 밖이라 못 읽음. 이 저장소의 기존 oauth.py(같은 패턴으로 만들어진 것)를 확장함. studios의 소유자 전용 scope와 다르면 알려 주세요.
- Cloudflare Access: `/oauth/authorize`와 `/agents`는 로그인된 소유자 이메일 헤더가 필요하고, `/oauth/register`·`/oauth/token`·`/oauth/revoke`·`/.well-known/*`·`/mcp`는 Access를 우회해야 클라이언트가 닿음. 이미 기존 OAuth가 동작 중이면 `/oauth/revoke`만 새 경로라 같은 우회 규칙에 들어가는지 확인 필요(설정은 건드리지 않음).

- 2026-12-11 (MCP 에이전트 OAuth 승인): 에이전트는 이제 OAuth 승인 화면으로 연결(소유자가 이름·역할·lane·읽기/쓰기 선택, 리프레시·revoke, `/agents` 소유자 화면). `FIXER_MUSE_TOKEN` 제거(아래 옛 Muse 안내 ①②는 무효), LUCY/LARA/MOTOKO/HERMES 토큰은 legacy로 유지. (logs/sessions/2026-12-11-oauth-agents.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`의 `FIXER_OAUTH_ALLOWED_EMAILS`에 소유자 이메일 넣기(**비면 아무도 승인 못 함**) 및 `FIXER_MUSE_TOKEN` 줄 지우기 ② FIXER 컨테이너 다시 만들기(.env 반영 + DB 열 추가 자동) ③ Cloudflare Access에서 `/oauth/revoke`가 `/oauth/token`과 같은 우회 규칙에 들어가는지 확인(내가 설정은 안 건드림).
  - **새 에이전트 연결법**: 에이전트의 MCP 설정에 `https://<FIXER 주소>/mcp`만 넣기(토큰 값 없음) → 에이전트가 열어 주는 승인 화면에서 소유자 계정으로 로그인 → 이름(예 muse)·역할·lane(company는 직접 체크)·권한 고르고 "연결 허용". 끊기: `/agents`(저장소 설정 화면 링크)의 X 버튼. Hermes는 지금 .env 토큰 그대로 두고, 나중에 OAuth로 옮기려면 같은 방식으로 이름 hermes·역할 hermes로 연결.

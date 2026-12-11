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

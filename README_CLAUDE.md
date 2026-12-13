# README_CLAUDE (/save)

> 최종 갱신: 2026-12-13

## 현재 상태
- 2026-12-14 (문서함 필터·라벨): /events에 kind·result·actor·q 필터(SQL, q는 %·_ 글자 그대로), 한글 종류 라벨·결과 배지·empty-state, idx_events_kind/result 추가. 바뀐 파일 events.py·ui.py·events.html·base.html·icons.py·schema.sql, 새 테스트 `tests/test_events_filters.py`. 전체 pytest 미확인, 브라우저 미확인. logs/sessions/fixer-2026-12-14-events-filters.md
- 2026-12-14 (작업 화면 rev·버튼 위로·긴 칸 접기): 수정 폼 숨은 `rev`(updated_at)로 옛 폼 저장은 409+저장된 값 비교+"그래도 덮어쓰기", `db.update_task(expected_updated_at)`는 한 쓰기 트랜잭션 안에서 검사, 완료·종료·다시 열기·다시 보내기·승인 버튼은 상단 한 블록, 작업 지시서·보낸 지시서는 details. 바뀐 파일 db.py·ui.py·task.html·base.html, 새 테스트 `tests/test_task_detail_rev.py`. 같은 초 상태 변경은 rev가 같을 수 있음(저장 경로는 보장). 브라우저 미확인. logs/sessions/fixer-2026-12-14-task-detail-rev.md
- 2026-12-14 (작업함 검색·복귀): /inbox·/{lane}에 q(제목·저장소·번호)·repo 필터(SQL), 작업 카드 `?next=`와 처리 뒤 목록 복귀 + `msg` 안내(saved·done·closed·reopened·resent·approved). 새 테스트 `tests/test_inbox_search.py`·`tests/test_task_next.py`, 관련 기존 174개 통과, 전체 pytest 미확인. 실패한 POST 화면은 next를 잃음. logs/sessions/fixer-2026-12-14-inbox-search.md
- 2026-12-14 (화면 비용 줄이기): 배지는 SQL COUNT 3개(`db.count_open_badge`), 작업함은 긴 열을 안 읽는 `light=True`, 화면은 그대로. 인덱스는 이득 없어 추가 안 함. 새 테스트 `tests/test_ui_cost.py`. 자세한 건 logs/sessions/fixer-2026-12-14-ui-cost.md
- 2026-12-14 (화면 POST 같은 사이트 검사·HTML 오류 화면): 브라우저 폼 POST 14개에 `require_same_origin`(Origin 불일치·`Sec-Fetch-Site: cross-site`면 403), 브라우저(Accept text/html)가 화면 경로에서 받는 400/403/404/409/422/500은 `templates/error.html`로 표시(예외 문구·traceback 없음, 500은 log.exception). /api·/mcp·/oauth 등은 기존 응답 그대로. 새 테스트 `tests/test_ui_guard.py` 39개 + 관련 기존 153개 통과, 전체 pytest 미확인. 아이콘은 triangle-alert만 사용(file-question 안 씀). [[fixer-2026-12-14-ui-guard]]
- 2026-12-13 (Hermes→뮤즈 에스컬레이션): SOUL.md·config.yaml `fixer` 웹훅 prompt·README가 답 못 하는 질문은 `escalate_to_muse`, 위험 항목만 `escalate_to_lucy`로 안내. 새 테스트 포함 hermes·muse_chain 40개 통과, 전체 pytest 미확인. 주인이 NAS에 두 파일 복사 후 Hermes 재시작 필요. [[fixer-2026-12-13-runner-hook-20261213-144757-e437a8]]
- 2026-12-13 (주인 결정 탭): 작업에 `owner_only` 표시(불리언 열). 발송 제외, 작업 목록 "주인 결정" 구역, 질문함 용용 목록에 작업으로 함께 표시·완료/메모(`owner_answered` 웹훅), MCP `owner_only`, `[주인 할 일]` 이전. 새 테스트 10개·관련 130개 통과, 전체 pytest·브라우저 미확인. [[fixer-2026-12-13-runner-d79cbc]]
- 2026-12-13 (PR #170 충돌 해결): origin/main을 병합, README 상태 줄만 충돌해 양쪽 유지. 전체 pytest는 시간 제한으로 못 끝냄(일부 실패 없음). [[fixer-2026-12-13-runner-hook-20261213-050928-c60b83]]
- 2026-12-13 (아바타 보여주기): 루시·타치코마·에르메스 노드를 동그라미로, 루시 오른쪽에 미우 노드(`/questions?to=muse` 링크) 추가, 에르메스·미우도 관리자 탭에서 그림 올리기 가능. 아바타·흐름도·폰 테스트 통과(전체 pytest는 너무 느려 못 끝냄), 브라우저 미확인. [[fixer-2026-12-13-runner-hook-20261213-013116-387c78]]
- 2026-12-13 (PR #172 pytest 수정): 요약줄 아이콘화로 `test_inbox_merged` 2개가 옛 글자를 찾아 실패 → aria-label·title 확인으로 고침. 전체 pytest 769 통과(3묶음). lane.html 변경 없음. (logs/sessions/fixer-2026-12-13-pr172-pytest-fix.md)
- 2026-12-13 (작업함 정리): 우선순위 필터 줄 제거(정렬 링크는 유지), 요약줄(진행중·대기 등)과 "대기중" 배지는 아이콘+개수만(글자는 툴팁). 참고 이미지는 못 받음, 브라우저 미확인. [[fixer-2026-12-13-runner-hook-20261213-020639-514337]]
- 2026-12-13 (열린 PR 방치 막기): #167로 대체된 #165가 충돌 상태로 열린 채 "CI 통과, 머지 대기"로 표시되며 저장소를 막던 것 수정. 검토 단계 PR이 충돌이면 대기 사유에 "충돌, 해결 필요"(`ci_result=conflict`). 충돌 PR이 2시간 넘게 다른 작업을 막으면 루시에게 `conflict` 이벤트 1번. 수정 작업(fix_pr)의 PR이 부모 브랜치가 아닌 곳(main)에 병합되면 부모 PR을 코멘트와 함께 자동으로 닫음(`github.close_pr`, `get_pr`에 `base_ref`). 막힘 텔레그램은 24시간에서 3시간으로. #165는 수동으로 닫음. 새 테스트 5개 포함 전체 pytest 765 통과.
- 2026-12-13 (미우용 질문함): 질문함에 "미우(뮤즈)가 답할 질문" 탭(`/questions?to=muse`, 뮤즈 단계 열린 질문만, 보관함 없음) 추가. 참고 이미지는 못 받음(302). 새 테스트 통과, 브라우저 미확인. [[fixer-2026-12-13-runner-hook-20261213-005001-a7540d]]
- 2026-12-12 (PR #165 다시 적용): `escalate_to_lucy` note를 Hermes·Muse 모두 필수로(없거나 공백이면 400). 충돌 난 #165를 main에서 새 브랜치로 다시 만듦, 자동 에스컬레이션 사유는 그대로. [[fixer-2026-12-12-runner-hook-20261212-140942-4bf920]]
- 2026-12-12 (멈춤 방지·관리자 탭, 클라우드 세션): #149 다시 보낸 작업이 `waiting_repo`에 들어가면 영영 안 나가던 것 고침(`is_eligible` 예외에 waiting_repo). #150 확인 대기 PR이 다른 작업을 막으면 CI 빨강 2시간 뒤 `[CI 수정]` 작업(fix_pr)·24시간 뒤 텔레그램(하루 1번)·PR 상태 못 읽음을 메모·대기 사유에 표시. #151 막는 작업이 없는데 대기면 옛 메모 대신 아직 안 나간 이유 표시. #154 헤더 관리자 탭(/agents)에서 API 키 칸만 있는 앱용 `fxo_` MCP 키 발급(해시만 저장·한 번만 보임·기간 30/90/365/끝 없음), /mcp가 `Authorization: 키`·`X-Api-Key`도 받음, 폰 헤더 8아이콘 한 줄. 같은 세션: #133 홈 폰 앱 칩, #134 에이전트 목록 GBrain group, #140 충돌 해결. 전체 pytest 711 통과·CI 초록, 관리자 화면은 Playwright 360·390px 확인. Meta AI(Miu)가 muse 역할 키로 연결됨(주인 확인).
- 2026-12-12 (질문 체인 코드 진짜로 추가): `escalate_to_muse`(Hermes)·`escalate_to_lucy`(Hermes·Muse), `questions.route_to='muse'`+`muse_sent_at`, Hermes 10분 시간 초과·무료 LLM 넘김은 뮤즈가 준비됐으면 뮤즈 단계 먼저(아니면 바로 루시), 뮤즈 웹훅(선택)·`MUSE_ANSWER_TIMEOUT_MIN`(기본 30) 시간 초과·웹훅 실패 시 루시, 루시 웹훅은 질문당 1번. 질문함 루시 탭은 루시 단계만(+`?level=` 필터). 새 `tests/test_muse_chain.py` 15개 포함 관련 파일 통과, 전체 pytest는 느려서 못 돌림. (logs/sessions/2026-12-12-muse-chain-code.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`: 뮤즈를 웹훅으로 깨울 때만 `FIXER_MUSE_WEBHOOK_URL`·`FIXER_MUSE_WEBHOOK_SECRET`, 필요하면 `MUSE_ANSWER_TIMEOUT_MIN`(모두 선택) ② FIXER 컨테이너 다시 만들기(DB 열 자동 추가) ③ Hermes `data/config.yaml` MCP include에 `escalate_to_muse` 추가(`deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ④ 뮤즈 MCP는 OAuth로 이미 연결돼 있어야 함.
- 2026-12-12 (/agent-pending 키 없이 읽기): `FIXER_PENDING_PUBLIC_AGENTS`(선택, 기본 muse)에 적은 에이전트는 `GET /agent-pending?agent=muse`를 키 없이 읽음(`FIXER_PENDING_KEYS` 비어도 200, 응답은 세 필드뿐). 지원 안 하는 이름은 404, 목록이 비면 예전처럼 401. 다른 에이전트는 키 검사 그대로. test_pending 12개 통과, 전체 pytest 끝까지 못 돌림. (logs/sessions/2026-12-12-pending-public-agents.md)
- 2026-12-12 (수정 PR 병합 뒤 부모 PR 다시 검토): `automerge._review_after_fix`가 CI 수정 작업의 PR이 부모 PR 브랜치에 병합(또는 직접 push)되면, 부모 CI가 끝나 초록일 때 루시에게 `needs_review` 이벤트를 1번 보냄(CI 진행 중이면 다음 틱에 재시도, 병합은 FIXER가 안 함). `waiting_repo` 안내에 `PR #N: CI 통과, 머지 대기` 등 부모 PR 상태 추가. 새 테스트 8개 포함 전체 pytest 739개 통과. 실제 GitHub·루시 연동은 미확인. (logs/sessions/2026-12-12-parent-pr-review-after-fix.md)
- 2026-12-12 (관리자 탭 아바타 올리기): 관리자 탭에 에이전트별 그림 올리기·"기본으로". 저장은 `<FIXER_DATA_DIR>/avatars/`(패키지 폴더 안 씀), `avatar_url()`은 올린 그림→기본 PNG→"" 순서에 `?v=mtime`, 서빙 `GET /avatars/<id>`. 매직 바이트 검사(png·jpg·webp), 2MB, id `[a-z0-9_-]`, 소유자+Origin 검사. 새 `tests/test_avatar_upload.py` 통과 + 관련 테스트 통과. 전체 pytest·브라우저 표시·실제 NAS 볼륨 유지는 미확인. (logs/sessions/2026-12-12-avatar-upload.md)
- 2026-12-12 (PR #158 CI 수정): `FIXER_PENDING_KEYS`를 `config.SECRET_KEYS`에 등록, `pending.py` 최신 질문 정렬에 `rowid DESC` 추가. pending·fixer 테스트 23개 통과, 전체 pytest 완주 못 함. (logs/sessions/2026-12-12-pending-ci-fix.md)
- 2026-12-12 (에이전트별 열린 질문 개수 주소): `GET /agent-pending`(고정 경로, Bearer 또는 `?key=`). `.env`의 `FIXER_PENDING_KEYS=agent:key,...`로 키가 에이전트를 정함(hermes·muse·lucy만, owner 불가). 응답은 `{"agent","open","latest_id_hash"}` 뿐, `Cache-Control: no-store`, 키는 상수 시간 비교, 틀리거나 없으면 401, 설정이 비면 404. 에이전트가 볼 수 있는 lane만 셈(muse·hermes는 개인만, lucy는 둘 다). 속도 제한은 앱에 도우미가 없어 넣지 않음. 새 `pending.py`, `tests/test_pending.py` 7개 통과. (logs/sessions/2026-12-12-agent-pending.md)
  - **주의**: PR #148(질문 체인)은 문서만 main에 들어가 코드(`escalate_to_muse` 등)가 없음. 그래서 뮤즈 단계는 `questions.route_to = 'muse'`로 셈(루시 단계는 `route_to`가 비었거나 'lucy'). 체인 코드가 같은 값을 쓰면 그대로 맞고, 다른 열을 쓰면 `pending.count_open`만 고치면 됨. 테스트는 DB에 직접 'muse'를 넣어 확인.
  - **용진이 NAS에서 할 일**: ① FIXER `.env`에 `FIXER_PENDING_KEYS=muse:<길고 무작위 키>` 추가(키는 커밋 금지) ② FIXER 컨테이너 다시 만들기 ③ Cloudflare Access에 우회 규칙 1개: 경로 `/agent-pending` (내가 설정은 안 건드림) ④ 뮤즈 훅이 `GET https://<FIXER 주소>/agent-pending`에 `Authorization: Bearer <키>`를 보내 `open` 또는 `latest_id_hash`가 늘 때만 깨우기. `?key=`는 주소 기록에 남을 수 있어 Bearer 권장.
- 2026-12-12 (아바타 PNG 패키지 포함): package-data에 `static/avatars/*` 추가(옛 `static/*`는 하위 폴더를 안 잡아 설치본에서 404). 새 `tests/test_package_data.py`(static·templates 전 파일이 패턴에 걸리는지, 패턴 빼면 실패 확인). 이미지 빌드·NAS 배포 후 확인은 안 함. (logs/sessions/2026-12-12-avatar-package-data.md)
- 2026-12-12 (아바타를 main에 합침): PR #144 아바타 브랜치를 main에 merge, 충돌 3개(README·base.html·home.html) 해결. 에이전트 표·역할·스켈레톤은 main 그대로, 사진(`gic` 매크로)을 카드와 빈 카드에 얹음. PNG 8개 그대로. `tests/test_avatars.py` 3개 통과, 전체 pytest는 아래 PR에 결과 적음, 브라우저 표시 미확인. (logs/sessions/2026-12-12-avatars-merge.md)
- 2026-12-12 (문서함·저장소 속도·검색): `/repos`는 DB만 읽음(GitHub 목록·CI는 스케줄러 `github-sync`가 10분마다 `gh_repos`·`gh_ci`에 저장), `?q=` 이름 검색(쪽·저장 리다이렉트에 유지), `/events`는 인덱스 추가·같은 기록 `×N` 묶음·태그 칩. 시험용 DB에서 /repos 3.4s→약 20ms. 관련 테스트 185개 통과, 전체·실제 NAS 시간·브라우저 미확인. [[fixer-2026-12-12-runner-hook-20261211-024421-082cf8]]
- 2026-12-12 (에이전트 카드 정리·속도): 홈 요청이 GBrain을 부르지 않고 마지막 좋은 목록(메모리·DB `kv`)으로 그림, 5분마다 백그라운드 갱신. `clean_profile`·`clip_profile`, 카드 360폭·min-height·"더 보기"·"—"·스켈레톤. 별칭은 기존 LEGACY 사용. 관련 테스트 통과, 전체·브라우저 표시 미확인. [[fixer-2026-12-12-runner-hook-20261210-213901-10d21e]]
- 2026-12-12 (질문 체인 Hermes→Muse→Lucy): 질문에 처리 단계(hermes/muse/lucy), `escalate_to_muse`(Hermes)·`escalate_to_lucy`(Hermes·Muse, note 필수), 뮤즈 웹훅·30분 시간 초과·웹훅 실패 시 자동 루시, 루시 웹훅은 질문당 1번. 질문함 루시 탭은 루시 단계만+필터. 새 테스트 13개 통과, 전체 pytest는 끝까지 못 돌림. (logs/sessions/2026-12-12-question-chain.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`에 `FIXER_MUSE_WEBHOOK_URL`·`FIXER_MUSE_WEBHOOK_SECRET`(뮤즈를 웹훅으로 깨울 때만, 선택)·`MUSE_ANSWER_TIMEOUT_MIN`(선택, 기본 30) ② FIXER 컨테이너 다시 만들기(DB 열 자동 추가) ③ Hermes `data/config.yaml`의 MCP include에 `escalate_to_muse` 추가(`deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ④ 뮤즈는 OAuth로 연결(이름 muse).
- 2026-12-11 (에르메스 시간·추이 차트): 에르메스 시각 KST 변환·제목 60자 통일, 추이 차트 축·격자·리셋·급증 표시·요약 카드·기록 없음 범례. 관련 테스트 통과, 전체 pytest·브라우저 확인 미확인. [[fixer-2026-12-11-runner-hook-20261211-044002-c80067-2]]
- 2026-12-11 (MCP 에이전트 OAuth 승인): 에이전트는 이제 OAuth 승인 화면으로 연결(소유자가 이름·역할·lane·읽기/쓰기 선택, 리프레시·revoke, `/agents` 소유자 화면). `FIXER_MUSE_TOKEN` 제거(아래 옛 Muse 안내 ①②는 무효), LUCY/LARA/MOTOKO/HERMES 토큰은 legacy로 유지. (logs/sessions/2026-12-11-oauth-agents.md)
  - **용진이 NAS에서 할 일**: ① FIXER `.env`의 `FIXER_OAUTH_ALLOWED_EMAILS`에 소유자 이메일 넣기(**비면 아무도 승인 못 함**) 및 `FIXER_MUSE_TOKEN` 줄 지우기 ② FIXER 컨테이너 다시 만들기(.env 반영 + DB 열 추가 자동) ③ Cloudflare Access에서 `/oauth/revoke`가 `/oauth/token`과 같은 우회 규칙에 들어가는지 확인(내가 설정은 안 건드림).
  - **새 에이전트 연결법**: 에이전트의 MCP 설정에 `https://<FIXER 주소>/mcp`만 넣기(토큰 값 없음) → 에이전트가 열어 주는 승인 화면에서 소유자 계정으로 로그인 → 이름(예 muse)·역할·lane(company는 직접 체크)·권한 고르고 "연결 허용". 끊기: `/agents`(저장소 설정 화면 링크)의 X 버튼. Hermes는 지금 .env 토큰 그대로 두고, 나중에 OAuth로 옮기려면 같은 방식으로 이름 hermes·역할 hermes로 연결.
- 2026-12-11 (에이전트 신원·권한 표): 새 `agents.py` 표(lucy·lara·motoko·hermes·muse: 토큰 env, 레인, 허용 도구) 한 곳. MCP 호출마다 토큰으로 에이전트를 찾고 허용 안 된 도구는 403(`agent X is not allowed to call tool Y`), actor는 토큰에서 자동. 새 도구 append_note, muse 역할, 문서함에 actor 아이콘. 체인 로직은 아직 없음. (logs/sessions/2026-12-11-agent-identity-roles.md)
  - **용진이 NAS에서 할 일**: ① Muse 토큰 값을 직접 새로 만들기(다른 토큰과 겹치지 않게, 길고 무작위) ② FIXER `.env`에 `FIXER_MUSE_TOKEN=<값>` 넣기(비워 두면 Muse 꺼짐) ③ FIXER 컨테이너 다시 만들기(.env는 재생성해야 반영) ④ Hermes `data/config.yaml`의 MCP include 목록에 get_task_history, get_attachment, claim_event, append_note 추가(저장소 `deploy/hermes/config.yaml` 참고) 후 Hermes 재시작 ⑤ Muse 쪽 MCP 설정에 같은 토큰을 Bearer로. 토큰 값은 어디에도 커밋하지 말 것.
- 2026-12-11 (루시 사용량 선을 문서함에서): report_event 메모의 "주간 사용량 n%"를 루시 표본으로 저장(event_id로 중복 방지), 시작 때 backfill, 범례 "문서함 기록". 새 테스트 통과, 전체 pytest·브라우저 미확인. (logs/sessions/2026-12-11-usage-from-events.md)
- 2026-12-11 (에이전트 아바타): 흐름도 노드와 카드에 에이전트 사진(루시·탈리아·키위·레베카·바토·모토코·타치코마·V), 없으면 로봇 아이콘, 로드 실패 시 아이콘. 새 테스트 3개 통과. 브라우저 확인은 못 함. (logs/sessions/2026-12-11-agent-avatars.md)
- 2026-12-11 (PR 수정 작업은 저장소 대기 건너뜀): 새 `tasks.fix_pr`(번호/URL)가 막고 있는 열린 PR이면 `waiting_repo`를 건너뜀(실행 중 작업 잠금은 유지). MCP create/update_task·작업 화면 안내 추가. 새 테스트는 test_automerge.py. (logs/sessions/2026-12-11-fix-pr-skips-repo-wait.md)
- 2026-12-11 (저장소 집합 잠금): `repo_wait`가 repo+extra_repos 집합 교집합으로 실행·전송 중 작업과 열린 PR 단계를 막음(양방향). 새 테스트 9개 + 기존 repo_lock/review_pr 테스트 통과(test_automerge -k 11개). test_automerge·scheduler·mcp_dispatch·priority 합계 121개 통과. 전체 pytest는 미확인. (logs/sessions/2026-12-11-repo-set-lock.md)
- 2026-12-11 (회사 탭 사용량 배너): 회사 탭에 모토코 기록만으로 배너, 없으면 "회사 사용량 기록 없음", 개인 숫자 안 나옴. test_usage.py 18개 통과, 전체 pytest·브라우저 미확인. main 이미 최신. [[2026-12-11-company-usage-banner]]
- 2026-12-11 (PR #139 병합·pytest): `origin/main`(a3cf6b9, PR #135 에이전트 목록)을 `claude/hook-20261211-050712-b009aa`에 병합. README_CLAUDE.md 충돌만 양쪽 상태 줄 유지. 실패 1건은 `test_ui_html_features`의 `<script>` 개수(인박스 요약줄 스크립트 2개) — 기대값을 `len(pages)+3`으로 수정. 전체 pytest 614 passed. 브라우저 미확인.
- 2026-12-11 (작업함 실제 작업 먼저): 첫 비어 있지 않은 작업 구역만 열고, 위에 개수 요약줄(클릭 시 열고 스크롤) 추가. 새 테스트 3개 포함 inbox/gtasks/header 테스트 통과, 전체 pytest·브라우저 미확인. [[2026-12-11-inbox-real-work-first]] (logs/sessions/2026-12-11-inbox-real-work-first.md)
- 2026-12-11 (PR #135 병합 충돌): `origin/main`을 `claude/hook-20261211-034648-ebe87b`에 병합. main(#132 홈 폰·앱 단계, #138 질문함 탭, `finished_at` 등)과 PR #135(에이전트 노드 합침·`flow.LEGACY`·`migrate_agent_names`) 동작을 모두 유지.
- 2026-12-11 (홈 에이전트 목록 정리): codex 고정 노드→V, 쿠사나기 제거(모토코로 합침), 옛 이름(claudia·kusanagi·codex·Valerie)은 경계에서만 현재 id로 바꾸고 경고, DB는 `migrate_agent_names`로 한 번 이름 변경·병합, GBrain group대로 패널 배치, lucy·tachikoma는 일꾼 노드에서 제외. 주인이 정할 것은 로그 참고. [[fixer-2026-12-11-agent-list-merge]]
- 2026-12-11 (질문함 탭 개수): 탭 개수와 목록이 `ui._qfilter` 한 필터를 씀(현재 보기 기준, 링크가 view 유지). 아이콘 탭에 툴팁·aria-label, 빈 탭은 이유+보관함 링크. 질문 관련 테스트 90개 통과, 전체 pytest·브라우저 미확인. [[fixer-2026-12-11-questions-tab-counts]]
- 2026-12-11 (에르메스 시간·추이 차트): 루시 보류 메모(과제 269c80d4 먼저)에 따라 코드 변경 없이 종료. 머지 후 다시 실행. [[fixer-2026-12-11-runner-hook-20261211-044002-c80067]]
- 2026-12-11 (완료·종료 정렬): `tasks.finished_at`(트리거로 모든 경로 채움, 다시 열면 비움, 옛 행은 updated_at 보충)로 완료·종료 목록·MCP list_tasks를 완료 최신순 정렬, 카드에 완료 시각. 새 테스트 5개 통과, 전체 pytest·브라우저 확인 미확인. [[fixer-2026-12-11-runner-hook-20261211-041201-26b867]]
- 2026-12-11 (홈 폰 레이아웃·앱 단계): 폰용 두 번째 SVG(400폭, 같은 state), 앱 칩 단계를 GitHub–PR 사이로(GitHub 목록 1회 캐시, `FIXER_APP_LINKS`, `/flow.json` apps), 제목줄·범례·앱 패널·서랍 제거, 터치에서 툴팁 끔. 브라우저 없어 스크린샷·실측 못 함(DOM 테스트만). [[fixer-2026-12-11-home-phone-apps-stage]]
- 2026-12-11 (저장 버튼 통일): 작업 수정 화면의 저장 버튼 둘(위 우선순위·아래 본문)을 오른쪽 상단 하나로 합치고 우선순위를 수정 폼에 넣음. 폼 밖 버튼도 저장 중 잠금. 관련 테스트 통과, 전체 pytest·브라우저 확인 미확인. [[fixer-2026-12-11-runner-hook-20261211-013246-5a882c]]
- 2026-12-11 (루시 웹훅 한 번만): 'PR 병합 확인 필요' 질문 제거(PR 신호는 job_ended 하나), 깨우는 사건은 `lucy_webhook.wakes_lucy`/`WAKE_KINDS` 한 곳, 모든 웹훅에 `event_id`(`lucy_events` 표로 중복 차단), MCP `claim_event`, 안 맡은 사건은 `FIXER_LUCY_RESEND_MIN`(기본 30분)마다 최대 2번 같은 id로 다시 보냄, PR 병합·닫힘 시 연결 질문 자동 닫기. Lara 질문 작업은 job_ended+question_asked 둘 다 유지(주인이 정할 것). 루시 쪽에서 깨어나면 claim_event부터 부르도록 맞춰야 함. [[fixer-2026-12-11-lucy-wake-once]]
- 2026-12-11 (작업 우선순위): 작업에 priority(최우선/보통/낮음, 저장 top/normal/low, NULL=보통) 추가. 타치코마는 `db.list_eligible()`에서 우선순위 → 오래된 순으로 보냄(실행 중 작업은 안 멈춤, 저장소 한 작업 규칙 유지). 새 작업 폼·작업 화면·인박스 카드에서 지정/변경, `?pri=`·`?sort=priority`, MCP·API `priority`, 문서함 `[최우선]`. Hermes는 지정 불가(403). tests/test_priority.py 포함 전체 통과, 브라우저 표시 미확인. [[fixer-2026-12-11-runner-hook-20261210-234549-1eba47]]
- 2026-12-11 (헤더 내비 정리): 헤더를 작업 흐름·작업함·질문함·문서함·에르메스 | 추이·저장소 순으로, 아이콘은 `icons.NAV_ICONS`로 홈 도표와 공유, 호버·포커스·길게 누르기 툴팁, 활성 밑줄, 스크롤 시 어둡게, qbadge 마젠타. tests/test_header_nav.py·영향받는 기존 테스트 통과, 전체 한 번에는 못 돌림, 브라우저 수동 확인 미확인, 부품은 직접 구현. [[fixer-2026-12-11-runner-hook-20261210-222420-8a27e1]]
- 2026-12-11 (내 앱 패널 과제): 주인 변경(별도 패널·서랍 만들지 말 것, 앱은 GitHub–PR 사이 단계)에 따라 코드 변경 없이 종료. 새 과제에서 구현. [[fixer-2026-12-11-runner-hook-20261210-155421-114d2e]]
- 2026-12-10 (에이전트 활성도 감쇠): 에이전트 노드가 마지막 접속(last_seen·last_used 중 새것)이 오래될수록 어두워짐(`freshness()` 곡선, `--fresh`), 기록 없음은 점선·0.12, `/flow.json`에 last_contact·last_contact_text·freshness, 툴팁 KST, 범례, 카드 배지. 관련 테스트 통과, 전체 테스트·브라우저 표시 미확인, 부품 라이브러리 접속 불가로 부품은 직접 구현. [[fixer-2026-12-10-runner-hook-20261210-145808-bea73f]]
- 2026-12-10 (활성 구간만 애니메이션): 흐름도 간선에 id·data-edge, `/flow.json`에 `active_edges`(규칙 함수별 단위 테스트), 활성 간선만 펄스·끝 노드 숨쉬기, 대기 노랑·오류 빨강, 배지 count-up, 탭 숨김 일시정지. 배포 상태는 task_pipeline.deploy_wait 사용. 브라우저 표시 미확인. [[fixer-2026-12-10-runner-hook-20261210-141641-7486e5]]
- 2026-12-10 (홈 작업 흐름 레이아웃·위계): 흐름도를 960폭 한 벌로 다시 짜 5단 위계·가로 파이프라인·전 노드 링크·툴팁, 점 애니메이션 제거, 질문 칩은 범례 줄로, 오른쪽 `#apps-slot` 추가. 테스트 통과, 실제 브라우저 확인은 못 함. [[fixer-2026-12-10-runner-hook-20261210-130515-5b4594]]
- 2026-12-10 (사이버펑크 테마): 다크 단일 테마·디자인 토큰을 static/theme.css로, 템플릿·흐름도 하드코딩 색 제거, manifest·theme-color #07060d. 브라우저 표시 미확인. [[fixer-2026-12-10-runner-hook-20261210-123217-2380be]]
- 2026-12-10 (저장 중 화면 밝기): 오버레이 배경을 흰색 80%에서 페이지 배경색 35%로 바꿔 밝기 변화를 거의 없앰. 브라우저 표시는 미확인. [[fixer-2026-12-10-runner-hook-20261210-000617-45dfe9]]
- 2026-12-10 새벽 (열린 PR 정리·충돌 해결 작업 막기): #113(상위전달·실패 구역)·#116(저장 중 화면) README 충돌 풀어 머지, #116 CI 실패는 test_repo_pick이 공용 client의 주소 바꿔치기와 어긋난 것(테스트만 고침). #119 충돌 해결 작업은 보내기 직전 원래 PR이 병합·닫힘이면 닫고 안 보냄(drop_stale_conflict), 지시서 첫 줄 '# Task: [충돌 해결] 제목'. 러너 시작 기록이 FIXER 문서함에 들어오는 것 확인. 모두 머지, NAS 반영은 FIXER 업데이트 필요.
- 2026-12-09 (저장 중 화면): 새 작업·수정 저장 시 '저장 중…' 오버레이, 저장 버튼 글자 제거(아이콘만), 저장 뒤 인박스로 이동. 브라우저 표시는 미확인. [[fixer-2026-12-09-runner-hook-20261209-122857-15488b]]
- 2026-12-09 (러너: 상위전달·실패 구역): 인박스에 "상위 전달·실패" 구역을 진행 중 밑에 추가, 완료·종료에서 분리. [[fixer-2026-12-09-runner-hook-20261209-103739-c4dacc]]
- 2026-12-09 밤 (저장소 대기 보이기): #117 저장소 대기 작업 화면에 먼저 할 작업 링크·단계·'늦어도 HH:MM(약 N분 남음)', '지금 다시 확인' 버튼(POST /{lane}/tasks/{id}/recheck: 막는 작업 advance + run_pass, 잠금은 건너뛰지 않음). 러너 작업 #111·#115가 새 저장 규칙대로 logs/sessions 파일·README 한 줄로 기록, GBrain README 반영 확인. #113(상위전달 실패 탭)은 충돌 해결 작업이 저장소 대기 중.
- 2026-12-09 (텍스트 박스 크기 조정 막기): base.html textarea에 resize:none, 테스트 추가. [[fixer-2026-12-09-runner-hook-20261209-120235-f8b29b]]
- 2026-12-09 (PR #111 병합 충돌 해결): origin/main(#110·#112)을 병합. 충돌은 README뿐, 이 브랜치의 '최신 작업' 구역은 [[fixer-readme-archive-2026-12-09-pr111]]로 글자 그대로 옮김. 자세한 기록 [[fixer-2026-12-09-runner-hook-20261209-105748-9eec99]]
- 2026-12-09 낮 (러너 작업·설정 정리): 러너가 FIXER로 한 작업 #103 로고 배경, #104/#100 헤더 간격, #105 헤더 인박스 하나로, #106 메인 스크롤 고정, #107 폰 확대 막기, #108 사용량 추이에 루시 선, #109 hallmark 디자인 규칙 — 모두 머지·배포. 러너 → FIXER 기록 동작 확인(작업 기록에 claude-runner 완료 줄). Hermes 키·GBrain 에이전트 목록 설정 맞춤(주인 확인). gbrain-nas #248 시작 알림은 제목만·다시 보낸 작업은 기존 PR 보고, #249 PR 설명에 보고 요약 유지, #250 러너 정책 기록 지우지 않기(모두 머지, 러너 다시 빌드 전). 러너 작업이 README에 '## 최신 작업'을 쌓고 200줄 규칙 때문에 옛 기록을 지우던 것을 고침: 쌓인 구역은 [[fixer-readme-archive-2026-12]]로 옮기고 지운 기록은 git 이력에서 복구, 작업지시서 저장 규칙 변경.
- 2026-12-09 오전 (텔레그램 보고 → FIXER 대체 마무리): #98 작업 화면 '관련 기록'(백링크: 답을 기다리는 질문, 에르메스·루시·용용 답변, 작업 기록, 문서함 링크). #99 라라에게 보낼 때 문서함 `dispatched`/`dispatch_failed`(태그 dispatch, job:<id>), 작업 화면에 '러너 작업 <id>'. nas-runner #112 + fixer #91 배포 401에 이유 표시·따옴표 토큰 허용(nas-runner 401은 주인이 토큰을 맞춰 해결, 배포 ok 확인). gbrain-nas #247 러너 알림이 FIXER에 못 쌓이면 텔레그램으로, 알림에 task_id(thread) 붙임. 모두 NAS 미반영.
- 2026-12-09 (저장소 없이 저장한 작업): 새 `synology/app/repo_pick.py`. 저장소를 고르지 않고 저장하면(웹 새 작업·작업 수정·POST /api/tasks) Hermes API(FIXER_HERMES_URL+FIXER_HERMES_API_KEY(모델은 보내지 않음))에 알려진 저장소 목록(repo_choices)을 주고 하나를 고르게 함. Hermes 키가 없으면 FIXER_QA_LLM_*로 대신 물음. 목록에 없는 답·오류·미설정이면 예전처럼 저장소 없이 저장. 테스트 tests/test_repo_pick.py. 실제 Hermes의 /v1/chat/completions 응답은 미확인(가짜 서버로만 확인). NAS 미반영.
- 2026-12-08 오후 (초안 PR 병합·메인 흐름도): #88 "확인하고 병합"이 초안 PR(시간 초과 작업)을 일반 PR로 바꾼 뒤 병합, 자동 병합은 초안을 draft_pr 규칙으로 붙잡음. #89 메인 흐름도를 지금 구성으로(에르메스 노드·/hermes 링크·배지, 질문 → 에르메스 → 루시 → 용용, 멈춘 PR은 '멈추면 질문'). studios #372(프로젝트·보드 사진 추가)는 초안을 풀어 머지. 모두 NAS 미반영.
- 옮긴 옛 기록: [[fixer-readme-archive-2026-12]] #2026-12

## 확정된 결정
- 텔레그램(2026-12-09 주인 결정): 러너 알림은 FIXER 문서함으로. FIXER 주소·토큰이 없을 때 텔레그램 대체는 유지, FIXER가 못 받을 때도 텔레그램으로(#247). 사용량 한도·escalated 알림은 텔레그램에 남김. 텔레그램 답장으로 질문 답하기는 만들지 않음. 용용 질문 알림(ask_owner)만 텔레그램, 답은 FIXER 질문함.

## 다음에 할 일
- #168(열린 PR 방치 막기)은 깃허브에서 직접 머지함: NAS에서 FIXER 업데이트(`bot-update-fixer`)를 손으로 돌려야 반영. 뒤에 저장소 대기 화면에서 충돌 PR이 "충돌, 해결 필요"로 보이는지 확인.
- 루시가 "다시 적용(re-apply)" 작업을 만들 때 `fix_pr`에 원래 PR을 넣어야 원래 PR이 자동으로 닫힘(#167 작업에 fix_pr가 있었는지는 미확인).
- 깃허브에서 직접 머지한 PR은 FIXER가 배포를 안 돌림(자동 병합만 `bot-update-fixer` 실행). 손으로 머지하면 NAS에서 `bot-update-fixer`를 따로 돌리거나, main 머리 sha가 바뀌면 배포하는 기능을 넣을지 정하기.
- 배포 뒤 확인: "픽서 에이전트 카드 정리·속도" 작업이 저장소 대기에서 나갔는지, 안 나갔으면 작업 화면의 새 이유 문구 확인.
- 러너 확인: gbrain-nas 다시 빌드(#248~#250) 뒤 작업 하나 보내서 ① 텔레그램 조용 ② 시작 알림 제목 한 줄 ③ PR 설명에 한 일·바뀐 파일·확인한 것 ④ `logs/sessions/<저장소>-<날짜>-runner-<브랜치>.md` 생성·README에 한 줄만. FIXER도 업데이트해야 새 작업지시서 저장 규칙(#110)이 나감.
- NAS 업데이트 순서: ① gbrain-nas(claude-runner·claude-agent) → ② nas-runner(.env `NAS_RUNNER_FIXER_TOKEN`, 다시 빌드) → ③ FIXER(.env `FIXER_NAS_RUNNER_URL=http://127.0.0.1:7856`, `FIXER_NAS_RUNNER_TOKEN`=같은 값) → ④ Hermes 재시작 확인.
- 배포 뒤 확인: nas-runner를 쓰는 작업 하나가 끝까지 가는지(401=토큰 불일치, 404=nas-runner 토큰 없음). needs_review 작업이 질문함 루시 탭에 뜨는지.
- Hermes: data/config.yaml 방식으로 바꾼 compose를 저장소 `deploy/hermes`에도 반영(아직 저장소는 단일 파일 마운트). `API_SERVER_KEY`는 `data/.env` 값이 쓰임(확인).
- 주인이 닫을 PR: pantry #68, cBossard #109, gbrain-nas #237, fixer #101(모두 다른 PR이 대신함).
- 참고 이미지가 러너에서 안 보임: 작업 첨부 서명 URL(fixer.effortlesslab.com/api/attachments/…)을 받으면 이미지 대신 HTML(로그인 302)이 옴(studios #372, 용용 질문 버그 작업 둘 다). Cloudflare Access 우회 경로 또는 러너가 내부 주소로 받게 고치기(원인 추정, 미확인).
- FIXER 업데이트(#113·#116·#117·#119) 뒤 확인: 인박스 '상위 전달·실패' 구역, 저장 중 화면, 저장소 대기 남은 시간·'지금 다시 확인', 끝난 PR의 충돌 해결 작업이 자동으로 닫히는지.
- 저장소 설정: 자동 병합은 fixer·parts만 켬(meeting-minutes·studios는 선택). CI는 이제 자동.

- 토큰 대장: 주의사항의 토큰 짝을 FIXER 화면 한 곳에 두고 짝마다 맞음/다름/비어 있음을 보여주기(주인 요청, 언제 한번).

## 주의사항
- 토큰 짝(값은 적지 않음): FIXER `FIXER_LARA_TOKEN` = 러너 `RUNNER_FIXER_TOKEN` / FIXER `FIXER_NAS_RUNNER_TOKEN` = nas-runner `NAS_RUNNER_FIXER_TOKEN` / FIXER `FIXER_HOOK_SECRET` = 러너 `RUNNER_HOOK_SECRET` / FIXER `FIXER_HERMES_API_KEY` = Hermes `data/.env`의 `API_SERVER_KEY`(compose 옆 .env보다 data/.env가 이김) / FIXER `FIXER_GBRAIN_AGENTS_TOKEN` = GBrain에서 agents 권한만 켠 토큰, `FIXER_GBRAIN_URL`은 내부 주소. .env를 고치면 컨테이너를 다시 만들어야 반영됨.
- 이 파일은 지우지 않는다. 작업 기록은 `logs/sessions/`에, 넘치면 옮기기만 한다.

## 세션 기록

- [[fixer-2026-12-13-1-handoff]] — 열린 PR 방치 원인(충돌 PR이 머지 대기로 표시) 해결: #165 닫기, #168 충돌 표시·루시 알림·대체 PR 자동 닫기 #2026-12
- [[fixer-2026-12-12-1-handoff]] — FIXER 멈춤 방지(#149·#150·#151)와 관리자 탭 MCP 키 발급(#154), 열린 PR 정리 #2026-12
- [[fixer-2026-12-09-3-handoff]] — 열린 PR #113·#116 정리, 끝난 PR의 충돌 해결 작업은 보내지 않기(#119) #2026-12
- [[fixer-2026-12-09-2-handoff]] — 저장소 대기 남은 시간·지금 다시 확인 버튼, 러너 작업 GBrain 반영 확인 #2026-12
- [[fixer-2026-12-09-1-handoff]] — 러너 기록·보고 정리: 다시 보낸 작업 PR 보고, 보고 요약 유지, README 기록 복구·지우지 않기 규칙, Hermes·GBrain 키 맞춤 #2026-12
- [[fixer-2026-12-08-3-handoff]] — 텔레그램 보고를 FIXER로: 관련 기록(백링크)·보냄 기록·러너 알림 대체 경로, 배포 401 이유 표시 #2026-12
- [[fixer-2026-12-08-2-handoff]] — 초안 PR도 확인하고 병합, 메인 흐름도를 에르메스·질문 3단계 구성으로 #2026-12
- [[fixer-2026-12-08-1-handoff]] — 질문 3단계(루시→용용 자동 이관)·병합 버튼·nas-runner 연동 시간대 수정·여러 저장소 PR 정리 #2026-12
- [[fixer-2026-12-07-1-handoff]] — Hermes 1차 담당 NAS 가동, 루시 대신 답하기, 작업 하나에 여러 저장소(extra_repos), CI 자동 감지 #2026-12
- [[fixer-readme-archive-2026-12]] — 허브에서 옮긴 기록 #2026-12

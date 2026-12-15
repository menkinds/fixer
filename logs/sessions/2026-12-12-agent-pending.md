# 2026-12-12 에이전트별 열린 질문 개수 (/agent-pending)

- 새 `synology/app/pending.py`, `app.py`에 라우터 추가. `.env.example`에 `FIXER_PENDING_KEYS`(선택).
- 결정: 질문 체인 코드가 main에 없어 뮤즈 단계 = `route_to='muse'`로 정함. 속도 제한 도우미가 없어 생략. 알 수 없는 에이전트 이름·owner는 설정에서 무시. 열린 질문이 없으면 `latest_id_hash`는 빈 문자열.
- 테스트: tests/test_pending.py 7개 통과. 전체 pytest 결과는 PR 본문 참고.

- 2026-12-12 (에이전트별 열린 질문 개수 주소): `GET /agent-pending`(고정 경로, Bearer 또는 `?key=`). `.env`의 `FIXER_PENDING_KEYS=agent:key,...`로 키가 에이전트를 정함(hermes·muse·lucy만, owner 불가). 응답은 `{"agent","open","latest_id_hash"}` 뿐, `Cache-Control: no-store`, 키는 상수 시간 비교, 틀리거나 없으면 401, 설정이 비면 404. 에이전트가 볼 수 있는 lane만 셈(muse·hermes는 개인만, lucy는 둘 다). 속도 제한은 앱에 도우미가 없어 넣지 않음. 새 `pending.py`, `tests/test_pending.py` 7개 통과. (logs/sessions/2026-12-12-agent-pending.md)
  - **주의**: PR #148(질문 체인)은 문서만 main에 들어가 코드(`escalate_to_muse` 등)가 없음. 그래서 뮤즈 단계는 `questions.route_to = 'muse'`로 셈(루시 단계는 `route_to`가 비었거나 'lucy'). 체인 코드가 같은 값을 쓰면 그대로 맞고, 다른 열을 쓰면 `pending.count_open`만 고치면 됨. 테스트는 DB에 직접 'muse'를 넣어 확인.
  - **용진이 NAS에서 할 일**: ① FIXER `.env`에 `FIXER_PENDING_KEYS=muse:<길고 무작위 키>` 추가(키는 커밋 금지) ② FIXER 컨테이너 다시 만들기 ③ Cloudflare Access에 우회 규칙 1개: 경로 `/agent-pending` (내가 설정은 안 건드림) ④ 뮤즈 훅이 `GET https://<FIXER 주소>/agent-pending`에 `Authorization: Bearer <키>`를 보내 `open` 또는 `latest_id_hash`가 늘 때만 깨우기. `?key=`는 주소 기록에 남을 수 있어 Bearer 권장.

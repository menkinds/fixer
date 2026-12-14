# 2026-12-14 live refresh (/badge.json, 연결 끊김 배너, 새 항목 바)

- `GET /badge.json?lane=` → `{"questions": "<badge>", "n": <count>}`, no-store, 질문 글·id 없음. lane은 personal/company 외엔 무시. `/{lane}` 앞에 둠.
- base.html: `fixerLive` 스크립트 1개(30초 폴링, 보이는 탭만, 보이게 되면 즉시 1회), 연결 배너(`#live-banner`, role=alert, wifi-off), 새 항목 바(`#live-new`, bell). 자동 새로고침 없음.
- 좋은 응답 = ok + application/json. 2번 연속 실패면 배너, 다음 성공에 숨김. fetch는 `redirect: "manual"`.
- 모드는 `{% block livemode %}`: 기본 poll, lane·questions는 bar, agents는 off(폴링 없음), home은 home(자기 /flow.json 결과를 `fixerLive.report`로 보고).
- 새 항목 바: 페이지 로드 때 서버가 찍은 개수보다 n이 크면 표시, form 안 입력칸에 포커스가 있으면 blur 뒤에 표시.
- icons.py에 wifi-off, bell 추가(refresh-cw는 있었음).
- 테스트 `tests/test_live_refresh.py`(8개). 관련 기존 테스트 통과. 전체 pytest는 시간 제한으로 앞 33%만 확인. 브라우저 미확인(스크립트는 문자열 검사만).

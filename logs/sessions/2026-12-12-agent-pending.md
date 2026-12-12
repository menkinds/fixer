# 2026-12-12 에이전트별 열린 질문 개수 (/agent-pending)

- 새 `synology/app/pending.py`, `app.py`에 라우터 추가. `.env.example`에 `FIXER_PENDING_KEYS`(선택).
- 결정: 질문 체인 코드가 main에 없어 뮤즈 단계 = `route_to='muse'`로 정함. 속도 제한 도우미가 없어 생략. 알 수 없는 에이전트 이름·owner는 설정에서 무시. 열린 질문이 없으면 `latest_id_hash`는 빈 문자열.
- 테스트: tests/test_pending.py 7개 통과. 전체 pytest 결과는 PR 본문 참고.

# Lara 발굴 작업 (2026-12-15)
- 요청: menkinds 개인 저장소를 훑어 FIXER 과제 15~30개 작성.
- 결과: `gh repo list menkinds --limit 100`이 권한 거부되어 저장소 목록을 못 얻음. 과제 0개, 막힌 사실만 `docs/backlog/2026-12-15-lara-discovery.md`에 기록.
- 우회하지 않음. `git ls-remote`로 fixer 저장소 읽기는 가능함을 확인.
- 다음: gh 허용 또는 저장소 이름 목록을 받으면 재실행.

## 2차(후속) 실행
- 답변: gh 쓰지 말고 저장소 목록 17개를 `git clone --depth 1 https://github.com/menkinds/<repo>.git`로 받기.
- 결과: macromium만 clone 성공. 나머지 15개는 `could not read Username` 인증 실패로 건너뜀. fixer는 이 저장소를 직접 점검.
- macromium 점검: background.js·popup.js·picker.js·release.yml 읽음. node가 없어 테스트는 못 돌림. 과제 4개.
- fixer 점검: .env.example 주석·ALL_KEYS 일치, 100개 페이지, 아이콘 모두 문제 없음. 깨진 링크 1건(`[[fixer-2026-12-14-ui-guard]]`) 과제화.
- FIXER MCP 도구 없음 → 모두 registered: no. 테스트 코드는 바꾸지 않음(문서만 변경).

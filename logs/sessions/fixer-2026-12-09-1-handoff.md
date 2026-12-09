---
type: "handoff"
project: "fixer"
date: "2026-12-09"
session: 1
summary: "러너 기록·보고 정리: 다시 보낸 작업 PR 보고, 보고 요약 유지, README 기록 복구·지우지 않기 규칙, Hermes·GBrain 키 맞춤"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-09-1-case]]"
prev: "[[fixer-2026-12-08-3-handoff]]"
next: "[[fixer-2026-12-09-2-handoff]]"
gbrain: "전송됨"
---

# 2026-12-09 — 러너 기록·보고 정리: 다시 보낸 작업 PR 보고, 보고 요약 유지, README 기록 복구·지우지 않기 규칙, Hermes·GBrain 키 맞춤

## 한 일
- 저장 PR #102 머지(세션 3 기록).
- 꼬인 '픽서 헤더' 작업 정리: 러너에 세 번 들어감(#100 간격, #101 인박스 합치기, 세 번째는 새 커밋 없음). #100 충돌(README) 풀어 머지. #101과 같은 내용은 #105로 머지됨.
- gbrain-nas #248: 시작 알림은 작업 제목 한 줄(task_title), 같은 thread로 다시 보낸 write 작업이 새 커밋 없이 끝나면 그 브랜치의 열린 PR을 찾아 pr_url로 보고(find_open_pull_request). 머지.
- 텔레그램이 계속 오던 원인 안내: 러너→FIXER /api/events 기록 실패 때 대체 경로. RUNNER_FIXER_TOKEN = FIXER_LARA_TOKEN(GBrain 토큰 아님, Hermes 토큰은 403). 주인이 맞춘 뒤 작업 기록에 claude-runner 완료 줄 확인.
- Hermes "키를 거부했습니다": Hermes는 HERMES_HOME/.env(= data/.env)를 override=True로 읽어 compose 옆 .env 값을 덮음(hermes-agent 0.19 공개 패키지로 확인). data/.env의 API_SERVER_KEY를 FIXER_HERMES_API_KEY에 맞춰 해결(주인 확인).
- GBrain 에이전트 목록 경고: FIXER_GBRAIN_URL 내부 주소(127.0.0.1:8787) + agents 권한만 켠 GBrain 토큰으로 해결(주인 확인).
- 최근 변화 정리(#103~#109), PR #109(hallmark CSS) 내용 설명.
- gbrain-nas #249: PR 설명이 마지막 한마디(백그라운드 명령 알림 답)뿐이던 문제. parse_line이 '한 일'이 든 마지막 어시스턴트 글을 기억해 마지막 결과가 보고가 아니면 앞에 붙임. 정책에 백그라운드 명령 금지·매번 전체 보고. 머지.
- 기록 점검: 러너 작업이 README에 '## 최신 작업'을 쌓고, 작업지시서 '200줄 이하' 규칙 때문에 #104가 옛 기록을 잘라냄. fixer #110: 23구역·## 질문을 글자 그대로 보관 파일로, 지운 줄은 git 이력(c1b31b3, 2fc36f4, 26f2a65, 485447a)에서 복구, README 199→34줄, spec_template 저장 규칙을 세션 파일·README 한 줄·지우지 않기로. gbrain-nas #250 러너 정책에 같은 규칙. 둘 다 머지.

## 결정과 이유
- 러너 작업은 GBrain 세션 노트·AI_CASE_LOG를 만들지 않아도 됨(주인: "그정도 한계는 괜찮지"). 기록은 문서함·logs/sessions·README 한 줄.
- 텔레그램 대체 경로는 유지(FIXER가 못 받을 때 알림이 사라지지 않게).

## 막힌 점
- 러너 컨테이너가 #248 전 버전이라 시작 알림에 지시서 전체가 붙음(주인 다시 빌드 필요).
- Hermes 저장소 자동 지정은 실제 Hermes 응답으로 아직 미확인.

## 다음에 할 일
- 러너 다시 빌드 뒤 새 저장 규칙·보고 요약·시작 알림 확인.
- 토큰 대장(FIXER 화면에서 짝 확인) 언제 한번.

## 주인이 할 일
- [ ] gbrain-nas 러너 다시 빌드(#248·#249·#250)
- [ ] FIXER 업데이트(#110 새 작업지시서 저장 규칙)
- [ ] 작업 하나 보내 텔레그램 조용·PR 설명 요약·logs/sessions 파일 생기는지 확인
- [ ] 저장소 비운 작업 하나 저장해 에르메스가 저장소를 채우는지 확인
- [ ] PR 닫기: fixer #101, pantry #68, cBossard #109, gbrain-nas #237

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-09-1-case]]
- 이전: [[fixer-2026-12-08-3-handoff]]
- 다음: [[fixer-2026-12-09-2-handoff]]

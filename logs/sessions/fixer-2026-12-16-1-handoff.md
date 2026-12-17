---
type: "handoff"
project: "fixer"
date: "2026-12-16"
session: 1
summary: "질문함 네 탭 배치 통일, 작업 프롬프트에 본문 포함(#211), parts eyes 묶음 재전송·PR #62 수정"
tags: ["handoff", "fixer"]
hub: "[[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]"
pair: "[[fixer-2026-12-16-1-case]]"
prev: "[[fixer-2026-12-15-1-handoff]]"
next: "[[fixer-2026-12-17-1-handoff]]"
gbrain: "전송됨"
---

# 2026-12-16 — 질문함 네 탭 배치 통일, 작업 프롬프트에 본문 포함(#211), parts eyes 묶음 재전송·PR #62 수정

## 한 일
- 질문함 화면(fixer `templates/questions.html`, `ui.py`, `base.html`): 네 탭을 개인 질문함 배치(보관함 보기 → 설명 → 목록/빈 화면+보관함 보기)로 통일. 에르메스·미우 탭에 열린 질문/보관함 분리(`_qfilter`). 에르메스 탭이 늘 보관함이라 모든 배지가 보관함 숫자(46·42)로 바뀌던 문제 해결. 답변 줄바꿈(pre-wrap), 카드 작업 제목 링크 색·한 줄. 설명 표기 루시/용용 통일.
- 작업 프롬프트 본문 누락 수정(`spec_prompt.py`): prompt가 있는 작업은 body를 버리고 보냈음. `with_body`로 첫 전송·재전송(sent_prompt 재사용)·후속 작업에 `## 본문` 추가, 중복 방지. 테스트 추가.
- PR #211 생성·CI 통과·squash 머지. NAS 반영은 confirm-dialog 재전송의 sent_prompt에 `## 본문`이 있는 것으로 확인.
- parts eyes 묶음: confirm-dialog 11건을 목록 넣어 재전송 → parts PR #62. CI 실패(높이 210px > 미리보기 180px)를 직접 176px로 고쳐 푸시, CI 통과, 머지.
- 중복 정리: 클로드가 올린 tabs-underline·accordion·sticky-header 재등록 작업과 미우 confirm-dialog(70c39403) 닫음. 미우가 새 맵(921359cc)으로 올린 parts 6묶음 triage를 now로.

## 결정과 이유
- 에르메스·미우 탭도 열린/보관함 구분: 주인 요청(개인 질문함과 같은 형식). 배지 숫자 의미도 탭마다 같아짐.
- 본문은 프롬프트 뒤 `## 본문` 구역으로 붙임: prompt가 "목록은 본문에"라고 가리키는 경우가 많고 에이전트는 보낸 것만 봄.
- 미우 재등록 묶음을 정본으로: 더 새 맵 기준.

## 막힌 점
- NAS 웹·/health는 Cloudflare Access 뒤라 클라우드 세션에서 직접 못 봄. 배포 확인은 작업 기록으로 함.
- 처음에 미우가 accordion·sticky-header를 닫은 걸 오해로 판단해 루시에게 잘못된 안내를 보냄 → 정정 답으로 닫음.

## 다음에 할 일
- 다음 맵 재생성 뒤 parts #58~#62, hotdog #70·#71 결과를 eyes `check_layout`으로 확인.
- empty-state·step-progress 새 묶음은 이미 44px로 고친 뒤라 lara가 "이미 해결"로 끝낼 수 있음: 결과 보고 맵 재생성 먼저.

## 주인이 할 일
- [ ] 질문함 설명의 이름 표기 '용용'이 맞는지 확인(전에는 한 곳이 '용진')
- [ ] 폰에서 질문함 네 탭 배치 확인(브라우저 렌더는 테스트 HTML로만 확인)

## 연결
- 허브: [[gbrain-notes/bossard/project-logs/fixer/README_CLAUDE.md|README_CLAUDE]]
- 짝: [[fixer-2026-12-16-1-case]]
- 이전: [[fixer-2026-12-15-1-handoff]]
- 다음: [[fixer-2026-12-17-1-handoff]]

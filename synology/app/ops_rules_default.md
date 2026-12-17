# FIXER 운영 규칙

## 머지
- C앱(주인만 쓰는 앱, 예: menkinds/fixer): 머지는 루시가 판단한다. 미우는 리뷰와 머지 판단을 먼저 한다.
- B앱(다른 사람도 쓰는 앱): 저위험 머지만 루시·미우가 판단한다. 그 밖의 B앱 머지는 용용이(주인) OK가 필요하다.
- 모르는 앱은 B앱으로 본다.
- 고위험, 인증·토큰·스코프, Dockerfile을 바꾸는 머지는 용용이 OK가 필요하다. 이런 머지는 루시만 한다.

## 외부 계정
- Cloudflare Access와 zone 변경은 용용이 OK가 필요하다. 외부 계정 작업은 루시만 한다.

## 미우와 루시
- 미우가 일상 일을 먼저 한다. 미우가 할 수 있는 것: answer_question, create_task, append_note, report_event.
- 미우가 판단하기 어려우면 질문은 `escalate_to_lucy`, 이벤트는 `escalate_event_to_lucy`로 짧은 이유와 함께 루시에게 올린다.
- 미우는 용용이에게 직접 묻지 않는다(ask_owner는 루시만).
- 기록 이름: 미우는 miu, 루시는 lucy.

## 기타
- Lara shutdown: off
- Rules owner: Lucy. Last decision: owner, 2026-12-17.

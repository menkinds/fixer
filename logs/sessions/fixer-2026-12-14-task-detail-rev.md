# 작업 화면: 옛 폼 덮어쓰기 막기·버튼 위로·긴 칸 접기 (2026-12-14)

- `db.update_task(..., expected_updated_at=None)`: 읽기·검사·쓰기를 한 `BEGIN IMMEDIATE` 안에서 함. 값이 다르면 `TaskError(409)`, 아무것도 안 씀. None이면 예전 그대로. 같은 초에 두 번 저장해도 updated_at이 달라지도록 `_next_stamp`(저장된 값보다 항상 뒤)를 씀. MCP 반환값은 그대로.
- 확인: append_note·update_task(`update_task` 경로), `set_task_status`, `mark_sent`, `set_dispatch`, 결과 기록은 모두 updated_at을 바꿈. 코드 수정 없음. 같은 초 안의 상태 변경은 `_now()` 초 단위라 rev가 같을 수 있음(저장 경로만 보장).
- 화면 수정 폼: 숨은 `rev`. 409면 task.html을 409로 다시 그림(알림 role=alert, 입력값 유지, "지금 저장된 값" details에 다른 제목·메모·지시서만, "그래도 덮어쓰기" force=1, "새로고침해서 다시 열기" 링크). 다시 그린 폼은 옛 rev를 유지해 일반 저장은 또 409. 우선순위 메뉴·상태 버튼은 rev 안 씀.
- 완료·종료·다시 열기·다시 보내기·기획서 승인 폼은 상태·우선순위·저장소 줄 바로 아래 `#task-actions` 한 블록으로(confirm·action 그대로, 아래 옛 복사본 삭제). CSS `.taskacts`(44px, 640px 이하 줄바꿈).
- 작업 지시서는 `<details id="prompt-box">`(new·prep·held·needs_answer 또는 비었을 때만 열림, textarea는 폼 안), 보낸 지시서는 닫힌 details.
- 저장소 도움말: create는 repo 없으면 repo_pick 호출, edit는 작업에 저장소가 아직 없을 때만 호출(있는 작업을 비우면 비워짐). 그래서 edit 폼은 저장된 저장소가 없을 때만 문구 표시.
- base.html 저장 중 스크립트: 제출 버튼이 비활성화돼 name=force가 안 가는 것을 막으려고 제출자 값을 숨은 input으로 복사.
- 테스트: tests/test_task_detail_rev.py

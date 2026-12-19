# 질문 답변의 후속 작업 약속 검사 (2026-12-19)

- questions.followup_task_id 열 추가(schema.sql + db.py 누락 열 ALTER, 멱등). follow_up_job_id와 별개.
- answer_question: followup_task_id(전체 id 또는 8자 이상 접두사, 대소문자 무시)를 검증해 전체 id 저장(close·escalate). 없거나 모호하면 400.
- close·escalate 답변이 약속 문구(따로 고/올/등록/처리, 후속 작업, 별도 과제/작업, 추후, 나중에 고, follow-up task, separate task)를 담고 followup_task_id도, 실제 task id 토큰도 없으면 400(질문은 open 유지).
- 질문함 보관함 카드에 link 아이콘 배지 "후속 작업 <id 8자>"(후속 작업이 삭제되면 배지 숨김). 소유자 폼(/questions/lucy/.../answer)은 검사 안 함.
- 테스트 tests/test_question_followup_task.py 5개. 전체 998개 통과(3묶음으로 나눠 실행).

# 2026-12-14 아바타 칸 모바일 레이아웃
- agents.html `#avatars`: 줄 구조 변경, label[for]+숨김 file input, 작은 change 스크립트로 파일명 표시(JS 없어도 라벨은 열림).
- 함정: CSS의 `{#avatars`는 Jinja 주석 시작이라 `{ #avatars`로 씀.
- 테스트: tests/test_avatar_upload.py에 마크업 테스트 추가. 전체 pytest는 너무 느려 관련 파일만 실행(76 통과).
- 360px 렌더는 헤드리스 브라우저가 없어 못 함.

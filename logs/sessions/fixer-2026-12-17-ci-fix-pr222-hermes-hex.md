# PR #222 CI 수정: hermes.html 하드코딩 색 제거

- 원인: test_theme가 템플릿의 6자리 hex를 금지하는데, 요약 줄 스타일 `var(--warn,#b45309)`의 대체값이 걸림.
- 수정: `var(--warn)`으로 변경(theme.css에 --warn=neon-yellow 정의됨). 경고 색은 그대로 --warn.
- 확인: test_theme, test_hermes_status, test_muse_status, test_readme_links 31개 통과. 브라우저 미확인.

# AI_CASE_LOG (/save)

## 2026-12-04 fixer를 시놀로지 새 앱 플레이북에 맞춤
- 증상: step 1이 플레이북이 아닌 job 문서를 따라 구조가 어긋났다.
- 원인: Dockerfile, .env.example, fixer/ 가 루트에 있었고 compose는 브리지+ports+named volume, 0.0.0.0 바인드.
- 조치: NAS용 파일을 모두 `synology/`로 이동. compose는 `network_mode: host`, `.env` 호스트 경로, BIND 127.0.0.1.
- 교훈: 새 앱은 먼저 플레이북 체크리스트로 구조를 잡는다. 앱 안에 업데이트 기능을 넣지 않는다(nas-runner `bot-update-fixer`).

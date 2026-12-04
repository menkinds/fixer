# README_CLAUDE (/save)
## 이번 작업 (compose 구버전 호환, 2026-12-04)
- `synology/docker-compose.yml`: `env_file`을 짧은 형식 `- .env`로 변경(Synology Container Manager가 긴 형식 거부). `environment:` 블록 제거 → .env 값이 그대로 적용됨(FIXER_ENABLED=1 등).
- 기본값(127.0.0.1, 8830, /app-data, 0, 0)은 `synology/app/config.py` DEFAULTS에 이미 있고 키가 없거나 빈 값이면 적용됨. 코드 변경 없음. Dockerfile·volumes 그대로.
- `.env`는 이제 필수(없으면 compose 오류). README에 명시. `.env.example`의 기본값 있는 키에 "optional" 표기.
- NAS에서는 docker-compose.yml을 다시 복사하고 build를 다시 해야 함.

---

## 이번 작업 (패키지 폴더 이름 변경, 2026-12-04)
- `synology/fixer/` → `synology/app/` (git mv). 기능·API·UI 변경 없음.
- import `fixer` → `app`, uvicorn `app.app:app`, `python -m app`. pyproject: packages/package-data=`app`, 콘솔 스크립트 `fixer = app.cli:main` (이름·배포명 `fixer` 유지).
- Dockerfile: `COPY app ./app`. compose, .env.example, 환경 키, fixer.db, 포트는 그대로.
- tests/test_fixer.py: `synology/app/__init__.py` 존재, `synology/fixer/` 없음 검사 추가. README 경로 갱신.
- 확인: 루트에서 `python3 -m pytest -q` 31 passed. docker 없음, 이미지 빌드는 미확인.
- 주의: 옛 `pip install -e` 환경은 `pip install -e "synology[dev]"` 재실행 필요 (추정).
- 재현: `pip install -e "synology[dev]" && python3 -m pytest -q`

---
# 이전 작업 기록
## 이번 작업 (작업 API + 웹 UI, v0.2.0, 2026-12-04)
- SQLite: `{FIXER_DATA_DIR}/fixer.db`. 폴더 자동 생성, 스키마(`synology/app/schema.sql`)는 서버 시작(lifespan)과 첫 연결 때 적용. import만으로는 파일을 만들지 않음.
- 스키마: `tasks`(실사용) + `queue`/`locks`/`opinions`(미사용 자리). 삭제 API·버튼 없음.
- 모듈: `db.py`(규칙), `auth.py`(Bearer, hmac.compare_digest, 빈 값 무효), `api.py`(/api/tasks...), `ui.py`+`templates/`(한국어 HTML, 폰 폭), `icons.py`(Lucide SVG 인라인, `data-lucide`).
- 토큰: LUCY=양쪽, LARA=personal, MOTOKO=company. 없음/틀림 401, 다른 lane 403, lane 변경 400.
- triage: later→held, prep→prep, now→new. new/held/prep일 때만 상태 변경. 승인은 prep에서만(아니면 409).
- UI 경로: `/`, `/{lane}`, `/{lane}/new`, `/{lane}/tasks`(POST), `/{lane}/tasks/{id}`(GET/POST), `/{lane}/tasks/{id}/approve`. 다른 lane의 id는 404.
- 의존성 추가: jinja2, python-multipart. README 갱신.
- 건드리지 않음: compose, Dockerfile, .env.example(키 변경 없음), 스케줄러 스텁(여전히 no-op).

## 현재 상태
- 루트에서 `python3 -m pytest -q`: 31 passed (기존 16 + 신규 15).
- `fixer serve` 실제 기동: /health 200, /personal 200, fixer.db 생성 확인.
- docker가 없어 이미지 빌드는 실행 못함 (미확인).

## 결정
- Lucy 토큰 없이 웹 UI는 로그인 없음(Cloudflare Access 예정).
- Lucide는 CDN 스크립트 대신 인라인 SVG로 포함(네트워크 불필요). 경로 데이터는 기억에 의존해 옮김 (추정: 공식 파일과 대조 필요).
- GET /api/tasks/{id}는 있는 id가 다른 lane이면 403, 없으면 404.
- 승인 버튼 라벨: "기획서 승인".

## 다음 단계
- MCP, 스케줄러/디스패치, 구글 태스크 가져오기, 텔레그램, 의견 중계, GBrain, PWA는 미착수.
- NAS 배포는 YongJin이 `synology/`를 복사해 compose 실행 (.env에 DATA_HOST_DIR, 토큰 설정).
- NAS의 app-data 폴더 쓰기 권한은 미확인. 권한 변경 명령은 쓰지 않음.

## 재현
    pip install -e "synology[dev]" && python3 -m pytest -q
    cd synology && FIXER_DATA_DIR=/tmp/fx python -m app serve   # http://127.0.0.1:8830

---
# 이전 작업 기록
## 이번 작업 (플레이북 정렬, 2026-12-04)
- NAS용 파일(Dockerfile, docker-compose.yml, .env.example, .dockerignore, pyproject.toml, fixer/)을 `synology/`로 이동. 테스트·문서·CI는 루트.
- compose: `network_mode: host`, `ports:` 제거, named volume 제거, `${DATA_HOST_DIR:?}:/data`, `${APP_DATA_HOST_DIR:-./app-data}:/app-data`, environment에 PORT 8830·DATA_DIR·BIND 127.0.0.1. `build: .`.
- Dockerfile 기본 FIXER_BIND_HOST=127.0.0.1. .env.example에 DATA_HOST_DIR, APP_DATA_HOST_DIR 추가.
- 루트 `pytest.ini`(pythonpath=synology). CI: `pip install -e "synology[dev]"`, `docker build -f synology/Dockerfile synology` (push 없음).
- 테스트 추가: host 네트워크, ports/named volume 금지, 0.0.0.0 금지, synology 구조, 업데이트 기능 금지.
- `AI_CASE_LOG.md` 추가. README Docker 절 갱신.

## 현재 상태
- 루트에서 `python3 -m pytest -q`: 16 passed.
- docker 명령이 없어 `docker compose build`와 CI 이미지 빌드는 실행 못함 (미확인).

## 결정
- 앱 안 업데이트 기능 없음(소유자 규칙). 업데이트는 nas-runner 작업 `bot-update-fixer`만.
- DSM 작업·nas-runner는 건드리지 않음.
- 옛 compose의 FIXER_ENABLED/DISPATCH "0"은 environment에 유지.

## 나중에 YongJin이 등록할 bot-update.sh CONF 한 줄 (미등록)
    fixer|/volume1/docker/fixer|github|menkinds/fixer|yes|.env app-data data|

- 지킬 파일은 `.env app-data data` (추정: 확인 필요). 함께 받을 폴더는 비움 (추정).

## 다음 단계
- step 2: API, MCP, UI, dispatch (미착수).
- Cloudflare 터널(effortlesslab)+Access는 별도 작업.

## 재현
    pip install -e "synology[dev]" && python3 -m pytest -q
    cd synology && docker compose build   # DATA_HOST_DIR 필요

# README_CLAUDE (/save)

# README_CLAUDE (/save)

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

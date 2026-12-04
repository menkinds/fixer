# README_CLAUDE (/save)

## 이번 작업 (step 1 뼈대)
- 저장소 menkinds/fixer에 Python 3.12 + FastAPI 뼈대를 만들었다.
- 패키지 `fixer/`: config(기본값 로더), logging_setup(비밀값 마스킹), app(`GET /health`), cli(`fixer check`, `fixer serve`), scheduler(no-op stub), schema.sql(주석만).
- `.env.example`, Dockerfile, `synology/docker-compose.yml`(127.0.0.1:8830, /app-data 볼륨), `.github/workflows/ci.yml`(jobs: pytest, docker-build; push 없음), README 확장.

## 현재 상태
- `python3 -m pytest -q`: 12 passed.
- `fixer check`: 설정 이름 + OK만 출력. 가짜 토큰 값은 출력에 없음(테스트로 확인).
- `/health`: 200, body `{"status":"ok","app":"fixer","version":"0.1.0"}` (TestClient).
- docker 명령이 이 환경에 없어 이미지 빌드는 실행하지 못함 (미확인). CI docker-build job이 첫 검증.
- GitHub Actions 실제 실행도 미확인.

## 결정
- FastAPI 선택. health는 DB를 열지 않는다.
- Dockerfile에 사용자 전환/권한 명령을 넣지 않았다(금지 규칙). 컨테이너는 기본 사용자로 실행. 추정: 나중에 NAS에서 볼륨 권한 확인 필요.
- Docker 안에서는 FIXER_BIND_HOST=0.0.0.0, compose가 호스트 쪽을 127.0.0.1로 제한.
- 금지 단어 스캔 테스트는 `git ls-files` 기준이라 새 파일은 `git add` 후 검사된다.

## 다음 단계
- step 2: API, MCP, UI, 큐 dispatch, 테이블 구현.
- NAS 배포는 YongJin이 compose로 직접.

## 재현
    pip install -e ".[dev]" && python3 -m pytest -q
    FIXER_LUCY_TOKEN=dummy python3 -m fixer check

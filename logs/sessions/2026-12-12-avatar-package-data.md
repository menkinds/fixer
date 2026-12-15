# 2026-12-12 아바타 PNG를 설치 패키지에 넣기

- 원인: `synology/pyproject.toml`의 package-data `static/*`는 하위 폴더를 안 잡음. Dockerfile의 `pip install .`이 `static/avatars/*.png`를 설치하지 않아 `/static/avatars/lucy.png`가 404.
- 고침: package-data에 `static/avatars/*` 추가. `static/`·`templates/`의 다른 하위 폴더는 `static/icons`(이미 있음)뿐, templates는 평평함.
- 새 테스트 `tests/test_package_data.py`: `app/static`·`app/templates` 아래 모든 파일(재귀)이 package-data 패턴에 걸리는지 확인. 패턴을 빼면 실패하는 것 확인.
- Dockerfile·docker-compose.yml·PNG는 안 바꿈.
- 안 해 본 것: 실제 `pip install .` 이미지 빌드, NAS 배포 후 404 해소 확인.

- 2026-12-12 (아바타 PNG 패키지 포함): package-data에 `static/avatars/*` 추가(옛 `static/*`는 하위 폴더를 안 잡아 설치본에서 404). 새 `tests/test_package_data.py`(static·templates 전 파일이 패턴에 걸리는지, 패턴 빼면 실패 확인). 이미지 빌드·NAS 배포 후 확인은 안 함. (logs/sessions/2026-12-12-avatar-package-data.md)

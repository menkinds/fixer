# Hermes kit: .env에는 비밀값만 (2026-12-19)

- config.yaml: model.base_url을 고정값 http://127.0.0.1:3001/v1로 바꿈. model.default는 문서에 기본 모델명이 없어 ${HERMES_MODEL_NAME} 유지(이름을 지어내지 않음).
- .env.example: HERMES_MODEL_BASE_URL 제거(옮긴 곳을 알리는 주석 한 줄 남김), API_SERVER_KEY 추가(optional, FIXER_HERMES_API_KEY와 같은 값). HERMES_PAID_BASE_URL은 기본값이 없어 .env에 둠.
- README: 모델 바꾸는 법(config.yaml, .env, /model 명령) 설명.
- tests/test_hermes.py: 필수 키 목록에서 HERMES_MODEL_BASE_URL을 API_SERVER_KEY로 바꾸고 optional 검사에 추가.
- 질문: Hermes가 ${NAME:-기본값} 문법을 지원하는지 문서로 확인하지 못해 고정값을 썼다.

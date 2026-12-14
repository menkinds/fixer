# Lara 발굴 백로그 (2026-12-15)

| repo | 과제 수 | skipped |
|---|---|---|
| (전체) | 0 | yes — `gh repo list menkinds` 실행이 권한 거부(Permission denied)되어 저장소 목록을 얻지 못함 |

## 상태
- 이 실행 환경에서 `gh` 명령(`gh repo list`)이 거부되었다. 목록 없이 저장소를 추측하거나 근거 없는 과제를 쓰는 것은 "구체적이고 검증 가능" 조건에 어긋나므로 과제를 쓰지 않았다.
- 우회(curl로 GitHub API 직접 호출 등)는 하지 않았다. 권한 거부를 사람이 정한 제한으로 보았다.
- 확인된 것: `git ls-remote https://github.com/menkinds/fixer`는 동작함(읽기 가능). 즉 네트워크는 되고 `gh`만 막힘.
- FIXER MCP 토큰으로 `create_task`도 시도하지 않음(등록할 과제가 없음). registered: no

## 질문
- 이 헤드리스 세션에서 `gh`(repo list, pr list)를 허용해 주거나, 대상 저장소 이름 목록을 직접 줄 수 있나요? 둘 중 하나가 있으면 같은 작업을 다시 돌리겠습니다.

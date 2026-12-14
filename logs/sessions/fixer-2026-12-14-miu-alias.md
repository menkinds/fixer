# 2026-12-14 miu = 미우 (muse) 한 에이전트로

- 원인: flow.canon에 miu/미우/muse/뮤즈가 없어 GBrain 토큰 "miu"가 개인 그룹의 별도 타일(일반 봇 아이콘)이 됨. avatar_rows도 두 줄.
- 변경: flow.KNOWN에 miu·미우·muse·뮤즈→muse, hermes·에르메스·헤르메스→hermes. flowsvg `LEADERSHIP_NODES={"muse","hermes"}`를 agent_groups가 건너뜀(stub_cards도 따라서 제외). state()의 by_key 병합이 최신 접촉을 유지.
- 테스트: tests/test_miu_alias.py 2개 통과, flow/avatar/home/agent/ui 관련 약 60%+ 통과(시간 제한으로 끝까지 못 돌림, 실패 없음).
- 건드리지 않음: 리더십 미우 노드, MCP/OAuth, .env.

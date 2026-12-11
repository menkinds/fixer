# 2026-12-11 FIXER home: phone layout, apps stage, title bar and legend removed

## What changed
- Phone layout: a second SVG (400 wide, `flowsvg phone`) from the same `flow.state()`. CSS shows it at max-width 899px. The forced 860 px width is removed. Tiers: 주인 56 > 대장 48 > 운영 44 > 에이전트 40. Agents: 6 columns over both groups (split by group size), thin one-way divider kept.
- Apps stage: GitHub -> 앱 -> PR -> 배포 (new edges `edge-repo-app`, `edge-app-pr`; `edge-repo-pr` is removed). Chips come from `github.list_repos()` (one cached call per state) + FIXER_REPOS + default repos + repos with active work. `/flow.json` has `apps` and `apps_more`. Chip link: `FIXER_APP_LINKS` (bad pairs skipped), else the GitHub URL. Active chip: `--app-active:1` + glow; idle: 0, dim. 12 chips on desktop, 8 on phone, then a +N chip to /repos. No lane is guessed.
- Removed: title bar, `#apps-toggle`, `#apps-slot`, the 320 px column, `#flow-legend`. Kept: `#flow-note`, `#fresh-legend`. Question route: existing `edge-review` and `edge-you-lucy` animation.
- Tooltips: only with `(hover: hover)`. Touch: no tooltip, tap opens the target.
- `automerge.known_repos(listed=None)`, `FIXER_APP_LINKS` in config and `.env.example`.

## Tested
- New tests/test_home_phone.py; updated test_flow.py, test_flow_edges.py. test_flow*, test_home_*, test_hallmark_design, test_freshness, and files h-z passed in the runs. Files a-g were not all re-run after the last edit.
## Not tested
- No browser: headless Chromium fails here (missing libglib). No screenshots. Phone fit at 360 x 740 is calculated: viewBox 400 x about 786 (8 apps + 1 chip) = about 670 px at 360 wide; fewer apps are shorter. A short vertical scroll inside the diagram can happen at 360 x 740 with the notes lines.
- Tap size: 44 px at 393 px width and up; about 40 px for the app chip rows at 360.

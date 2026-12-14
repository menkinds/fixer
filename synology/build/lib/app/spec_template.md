# Task: {{GOAL}} ({{REPO}})

Write this spec in ASD-STE100 Simplified Technical English. Short sentences. One instruction per sentence. Active voice.

## Context
{{CONTEXT}}

## Standard rules
Follow these rules in every job.
- Write the spec and the report in ASD-STE100 Simplified Technical English. Use short sentences. Use one instruction per sentence. Use active voice.
- Add tests and run them.
- When you create or edit `.env.example`, put a one-line description comment directly above every key. Mark an optional key with the word `optional`.
- Keep application code under `synology/app/`.
- Use Lucide icons in the web UI.
- Do not add an in-app update button for NAS web apps.
- Do not guess a blocking decision. Write the question under `## 질문` and stop. If there is no question, write only `none` in that section.
- Do not change file permission bits. Do not run shell commands that change file permissions or file owners.

## Requirements
{{REQUIREMENTS}}

## Do not change
Do not change public payloads, auth, tokens, `docker-compose.yml`, `Dockerfile`, or file permissions, unless a requirement above says so.

## Definition of done (must be falsifiable)
Each item must fail if the work is wrong. "Looks fine" is not a check.
Prefer checks on the real artifact: rendered page, real endpoint response, real file, real message flow. Not only a unit-level calculation.
{{CHECKS}}
- [ ] Run pytest. All pass.

Before you report:
1. Run every check.
2. Fix what fails.
3. Run them again.
4. Report pass/fail for each check, with the evidence in one line.
5. If you cannot run a check, say which one and why. Do not assume it passed.

## Save before you finish (required, every job)
Do this as the last step, after the checks pass or after you stop.
1. Write the record of this job in a new file `logs/sessions/<repo name>-<YYYY-MM-DD>-runner-<branch suffix>.md`. The branch suffix is the current branch name after `claude/`. Write what you did, decisions, checks, next steps, and how to reproduce problems.
2. In `README_CLAUDE.md` at the repo root, add one line at the top of `## 현재 상태` for this job, with a link `[[<that file name without .md>]]`. Update `## 다음에 할 일` if needed. Do not add a new `## ` section. Do not copy the `## 질문` section into this file. If the file does not exist, create it in the /save skill format.
3. Write only facts from this job. Mark guesses as "추정" or "미확인".
4. Never delete or shorten old records. If `README_CLAUDE.md` is over 200 lines, move the oldest `## 현재 상태` lines word for word to `logs/sessions/<repo name>-readme-archive-<YYYY-MM>.md` and leave one link line.
5. Commit it in the same branch and PR as the work. Do not open a separate PR.
6. Do this also when the job fails or you cannot reproduce the problem.

## Report and PR description
ASD-STE100 Simplified Technical English. Include the check results above.

## .env.example rule
- If you create or edit `.env.example`, put a one-line description comment directly above every key.
- Mark an optional key with the word `optional` in that comment.

## 질문
If a decision blocks the work, write each question here and stop. Do not guess. If there is no question, write `none`.

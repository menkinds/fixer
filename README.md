# fixer

FIXER is an app for tasks and coding bots.
Tachikoma is the dispatcher inside FIXER. It hands tasks to coding bots.
Version 0.3.0 has config, masked logging, `fixer check`, `GET /health`, a task API, a web UI, an MCP endpoint, and the Tachikoma dispatcher.
Tasks live in SQLite. Wake calls, job polling, and imports come in later jobs.

## Install

Use Python 3.12.

    pip install -e "synology[dev]"

## Test

    pytest

## Check the settings

    fixer check

The command prints setting names and `OK`. It never prints values.
It does not use the network. It does not write files.

## Run the app

    FIXER_DATA_DIR=./data fixer serve
    curl -i http://127.0.0.1:8830/health

Open the web UI at `http://127.0.0.1:8830`.
The UI has two spaces: 개인 (`/personal`) and 회사 (`/company`). Each space has its own inbox.
You can add a task, open it, and edit the title, the memo, and the triage (바로, 나중, 준비 필요).
A task in status `prep` has a 기획서 승인 button. The UI has no login. Cloudflare Access will protect it later.
SQLite file: `{FIXER_DATA_DIR}/fixer.db`. The app creates the folder and applies `synology/app/schema.sql` at start.
The default `FIXER_DATA_DIR` is `/app-data`. Set it to a local folder for a local run.

## API

Every `/api/` route needs `Authorization: Bearer <token>`. `GET /health` is open.
Set `FIXER_LUCY_TOKEN` (both lanes), `FIXER_LARA_TOKEN` (personal only), and `FIXER_MOTOKO_TOKEN` (company only).
A wrong or missing token returns 401. A token on the wrong lane returns 403.

- `GET /api/tasks?lane=personal|company`
- `GET /api/tasks/{id}`
- `POST /api/tasks` with `{"lane", "title", "body", "triage"}`
- `PATCH /api/tasks/{id}` with `title`, `body`, `triage`. A lane change returns 400.
- `POST /api/tasks/{id}/approve` (valid when status is `prep`, else 409)

Triage `later` sets status `held`. Triage `prep` sets status `prep`. Triage `now` keeps `new`.
There is no delete route.

## MCP

FIXER has a streamable HTTP MCP server at `POST /mcp` on the same process and port (JSON responses, no streaming).
Send `Authorization: Bearer <token>`. The token rules are the same as for `/api/`:
`FIXER_LUCY_TOKEN` (both lanes), `FIXER_LARA_TOKEN` (personal only), `FIXER_MOTOKO_TOKEN` (company only).
An empty `.env` value is not a token. A missing or unknown token returns HTTP 401.
A tool call on a lane the token cannot use returns a tool error with `"code": 403`. It reads and writes nothing.

Tools: `list_tasks` (optional `lane`; without it, only lanes the token may use), `get_task`, `create_task`,
`update_task` (no lane change), `approve_plan` (status `prep`), `claim_task` (one running task per bot), `report_result`
(`done` or `failed`, optional `job_id`, `pr_url`, `note`).
Task fields `repo` (`owner/name`) and `prompt` (work spec) are also in the HTTP API.

    FIXER_DATA_DIR=./data FIXER_LUCY_TOKEN=local-test-token fixer serve
    curl -s http://127.0.0.1:8830/mcp -H "Authorization: Bearer local-test-token" \
      -H "Content-Type: application/json" \
      -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_tasks","arguments":{"lane":"personal"}}}'

A Cloudflare Access bypass for `/mcp` is not part of this repository.

## Work specs for Lara

A personal task can carry a work spec in the `prompt` field. Set it in the web form (작업 지시서), in MCP `create_task` or `update_task`, or in `POST /api/tasks` and `PATCH /api/tasks/{id}`. A 30 KB spec is fine (no length cap in the app).

Tachikoma builds the text it sends on every send, also after a usage-limit wait:

- **Spec present.** Tachikoma sends the `prompt` as written. It does not call an LLM.
- **Spec missing.** Tachikoma fills `synology/app/spec_template.md` (Lucy's job template) from the task. `title` is the goal. `body` goes into Context, and its list lines go into Requirements and checks. `repo` and `base` go into Context. An empty `body` leaves honest placeholders. The standard rules block lives in that same file. Edit the file to change the rules. No code change is needed.
- **`/save` guarantee.** Before every POST, `ensure_save_section` checks for the Save section (`## Save before you finish (required, every job)`, or both `/save` and `README_CLAUDE.md`). If it is missing, Tachikoma appends the section once. The `prompt` field is not changed.
- **`sent_prompt`.** The final text is stored in full in `sent_prompt` and shown read-only on the task page (보낸 지시서). A re-dispatch reuses it and does not call the LLM again. Editing title, body, repo, prompt, or base clears it.
- **Optional `timeout_min` and `base`.** `timeout_min` is a whole number from 10 to 120. Empty uses `FIXER_HOOK_TIMEOUT_MIN` (default 45). `base` is a branch name (`A-Za-z0-9._/-`). Empty uses `main`. Both go into the hook payload.
- **Optional LLM expansion.** Set `FIXER_SPEC_LLM_URL` to an OpenAI-compatible endpoint. A URL that ends in `/chat/completions` is used as given. Otherwise `/v1/chat/completions` is appended. Only a filled template is expanded, never a task `prompt`. `FIXER_SPEC_LLM_KEY` (optional) is sent as a Bearer token. `FIXER_SPEC_LLM_MODEL` (optional) is sent as `model`. When it is empty, the `model` field is left out. The timeout is 40 seconds. On any error the plain filled template is sent, and only the error type is logged.
- **Free LLM answers easy questions first.** Set `FIXER_QUESTION_ROUTE=llm` and `FIXER_QA_LLM_URL` (for example FreeLLMAPI at `http://127.0.0.1:3001`; `FIXER_QA_LLM_KEY`, `FIXER_QA_LLM_MODEL` optional). For each new personal question FIXER asks the model once, with the question and its task facts. The model may only close the question with a short answer (tagged `(무료 LLM)`) or hand it to Lucy. Any error, a bad reply, or no answer within `FIXER_HERMES_TIMEOUT_MIN` minutes sends it to Lucy. Company questions always go to Lucy. No Hermes container is needed.
- **Result.** When the hook job ends, `get_task` returns `status` (`done` or `failed`), `pr_url`, `result_note` (hook summary or error, up to 500 characters), and `sent_prompt`.

## Tachikoma dispatcher

Tachikoma runs inside the app process. It checks tasks every 15 seconds and after a create, edit, or approve.
`FIXER_DISPATCH` is the only send switch. The default is `0`: Tachikoma never calls a hook. It only sets `dispatch_status=shadow` and writes a log line.

Eligible task: status `approved`, or status `new` with triage `now`. Tasks in `held`, `prep`, `running`, `done`, `failed`, `escalated`, `closed`, and `archived` are not sent.

To turn on live sends for personal tasks (Lara):

1. Set `FIXER_HOOK_SECRET` in `.env`. Set `FIXER_HOOK_URL` only if the runner URL differs from the default `https://claude-hook.effortlesslab.com/hooks/run`.
2. Set `FIXER_DISPATCH=1` in `.env`.
3. Rebuild and restart the container.

A task needs a `repo`. Without it, Tachikoma does not call the hook. It sets `dispatch_status=blocked`.
The hook receives `repo`, `prompt`, `create_pr: true`, and `thread` (the task id). The prompt is the `prompt` field, or the title and body.
A task that fixes a PR (`fix_pr`) on that PR's own `claude/` branch (`base`) is sent with `branch` set to that branch and `create_pr: false`: the runner pushes to the PR branch and opens no PR of its own. A CI fix task is made once per PR head commit: while the head commit stays the same, FIXER makes no new one.
A task may also have `extra_repos` (up to 4): other repositories changed in the same job. The new-task form sets it when you pick several repositories (the first is `repo`). The hook then receives `extra_repos` as well. The runner (gbrain-nas claude-runner with `extra_repos` support) checks them out on the same branch and opens one PR per changed repository. FIXER keeps those PRs in `extra_prs`. A multi-repo task is never auto-merged: Lucy or the owner merges its PRs together.
Tachikoma takes the one personal running slot, sets `running`, and stores the job id. A failed call frees the slot and adds to `retry_count`. After 3 failures the status is `escalated`. A task is never sent twice.
Company dispatch is a stub: Tachikoma records `dispatch_status=stubbed`. It calls no hook.

## Lucy webhook events

FIXER wakes Lucy (POST to `FIXER_LUCY_WEBHOOK_URL`) once for each real event that needs her action. The list lives in
one place: `WAKE_KINDS` and `wakes_lucy()` in `synology/app/lucy_webhook.py`.

Wake events:
- `job_ended` with a PR (it is the only signal for a PR: FIXER makes no "PR 병합 확인 필요" question any more)
- `job_ended` without a PR when no retry is scheduled (done without PR, failed with the retries used up, escalated)
- `question_asked` from an agent (`ask_lucy` or a Lara `## 질문` item)
- `owner_answered`

No wake (only the 문서함 entry and the usual Telegram line): job retry, job sent, a failed job with an automatic retry
scheduled, status changes. When a task's PR is merged or closed, FIXER closes the open questions linked to that PR
with the note "PR merged" or "PR closed" and wakes nobody.

Payload fields: `event`, `event_id`, and per event: `task_id`, `title`, `lane`, `event_type`, `rules_failed`, `detail`,
`job_id`, `status`, `pr_url`, `summary`, `questions` (`job_ended`); `question_id`, `agent`, `lane`, `task_id`
(`question_asked`); `question_id`, `title`, `task_id`, `repo`, `pr`, `answer`, `answered_at` (`owner_answered`).
A resent event also has `resend` (1 or 2).

`event_id` is stable: `job_ended:<task id>:<job id>:<event type>`, `question_asked:<question id>`,
`owner_answered:<question id>`. FIXER stores every event in `lucy_events` before it sends, so one event_id is sent
once, also after a restart.

Claim rule: Lucy calls the MCP tool `claim_event` with the `event_id` before she works. The first claim succeeds. A
second claim returns "already claimed by <who> at <when>" (HTTP-style code 409) and Lucy's run must stop. If nobody
claims an event, FIXER sends the same event again (same `event_id`, no new question) every
`FIXER_LUCY_RESEND_MIN` minutes (default 30, `0` = off), at most 2 times. An event that has no work left (question
answered, PR merged, task closed) is not sent again.

### Miu first (optional)

`FIXER_MIU_FIRST_EVENTS=1` (default off, not a secret) lets Miu (Muse, token name `miu`) take Lucy's personal-lane events
first, to save Lucy usage. It works only when Miu is set up (`FIXER_MUSE_WEBHOOK_URL` or a `/agent-pending` key). With
the switch off, or Miu not set up, every event goes to Lucy as before.

- A new `job_ended`, `question_asked` or `owner_answered` event of the personal lane (an event without a lane follows its
  task; no task = Lucy) is stored in `lucy_events` as usual, but sent first to the Muse webhook
  (`FIXER_MUSE_WEBHOOK_URL`, same Bearer format) with `"first": "muse"` and the same `event_id`. Company events go to Lucy.
  Without a Muse webhook, Miu polls `list_pending_events` and nothing is sent. If the Muse POST fails after two tries, the
  event goes to Lucy at once (one 문서함 entry, actor `tachikoma`).
- A question that already passed the Muse level (Hermes -> Muse -> Lucy chain) goes to Lucy directly, never to Miu again.
- One shared lock: `claim_event` and `lucy_events.claimed_by`. In the Miu stage only `muse` and Lucy can claim (Hermes gets
  403). A second claim returns 409. A claim by Miu stops the fallback and the resend.
- Fallback: an event nobody claimed within `FIXER_MUSE_ANSWER_TIMEOUT_MIN` minutes (default 30; the old name `MUSE_ANSWER_TIMEOUT_MIN` still works) goes to Lucy once, with one 문서함
  entry. After that the normal Lucy resend applies. An event still in the Miu stage is never resent to Lucy.
- `escalate_event_to_lucy(event_id, note)` (muse only, `note` required): gives an event Miu claimed (or nobody claimed)
  to Lucy. Same `event_id`, payload plus `"escalated_from": "miu"` and the note. Lucy can then claim it (even if Miu
  claimed it before); Miu cannot claim it again. A second escalation returns 409.
- `list_pending_events` (no arguments, max 100, oldest first): `event_id`, `kind`, `task_id`, `payload`, `created_at`,
  `stage` (`muse` or `lucy`). Muse sees only unclaimed Miu-stage events; Lucy sees those and the escalated events
  Lucy has not claimed. Other roles get 403.

## API tests

    pytest tests/test_tasks.py


The default host is `127.0.0.1`. The default port is `8830`.
`.env` is required: copy `synology/.env.example` to `.env` and set values. Do not commit `.env`.
Values in `.env` are used as is. If a key is missing or empty, the app default applies (bind `127.0.0.1`, port `8830`, data dir `/app-data`, enabled `0`, dispatch `0`).

## Docker

All NAS files are in `synology/`: `Dockerfile`, `docker-compose.yml`, `.env.example`, and the `app/` package.
Copy `synology/` onto `/volume1/docker/fixer`. Do not edit the compose file on the NAS.

    cd /volume1/docker/fixer
    cp .env.example .env      # required; set DATA_HOST_DIR
    docker compose build
    docker compose up -d

The service uses `network_mode: host`. It listens on `127.0.0.1:8830`.
`DATA_HOST_DIR` mounts at `/data`. `APP_DATA_HOST_DIR` (default `./app-data`) mounts at `/app-data`. SQLite data goes to `/app-data`.
Updates use the nas-runner task `bot-update-fixer`. The app has no update feature.

### Deploy link to nas-runner

After an auto merge, FIXER runs a `bot-update-*` task through nas-runner.
Set two values in FIXER `.env`:
- `FIXER_NAS_RUNNER_URL`: for example `http://127.0.0.1:<nas-runner port>`.
- `FIXER_NAS_RUNNER_TOKEN`: the same value as `NAS_RUNNER_FIXER_TOKEN` in the nas-runner `.env`.

FIXER calls `POST /api/fixer/run` and `GET /api/fixer/result?name=...`. The API has no run id.
FIXER keeps a run mark `<task name>|<UTC time>`. A finish counts for this run only when `finished_at` is not before the mark.
`finished_at` has no time zone. FIXER reads it as NAS time with `FIXER_NAS_RUNNER_UTC_OFFSET` (default `+09:00`).

## Kiwi (Pickle)

Pickle Kiwi (the GBrain wiki assistant inside the Pickle app) and Lucy exchange questions through FIXER. Pickle cannot
receive webhooks, so there is no Kiwi webhook.

- Kiwi -> Lucy (real time): Kiwi calls `ask_lucy`. FIXER sends the normal `question_asked` Lucy webhook at once (no
  Hermes/LLM first line, no Miu-first).
- Lucy -> Kiwi (zero-token polling): Lucy calls `ask_kiwi` (Lucy only; personal lane, `route_to='kiwi'`, no webhook, no
  Telegram). Kiwi's scheduled `check.sh` does a plain GET on `https://fixer.effortlesslab.com/agent-pending?agent=kiwi`
  with no key (`{agent, open, latest_id_hash}`) and wakes Kiwi only when `open` grows or the hash changes. Kiwi reads with
  `list_questions` (default `to=kiwi`) and answers with `answer_question(action=close, answer=...)`. The answer sends one
  `question_asked` webhook to Lucy (`event_id` `question_answered:kiwi:<id>`, `answered_by: kiwi`). Lucy reads it with
  `list_questions(to=kiwi, status=answered)`.
- Tools Kiwi may call: `list_questions` (only `to=kiwi`), `answer_question` (only `close`, only its own open
  questions), `ask_lucy`, `report_event` (`question_answered`, `other`). Everything else gives 403. A Kiwi key is MCP only.
- MCP URL: `https://fixer.effortlesslab.com/mcp`. Kiwi questions show in 질문함 on the "키위" tab and never in Lucy's list.
- Owner: on `/agents` use "MCP 키 발급" with name `kiwi`, role `kiwi`, lane personal, scope write; give the key and the two
  URLs to Kiwi. On the NAS `.env` set `FIXER_PENDING_PUBLIC_AGENTS=muse,kiwi`. There is no `FIXER_KIWI_TOKEN`.

## Miu (muse role) limits, actor names, ops rules

Miu (Muse, token name `miu`, role `muse`) shares Lucy's daily FIXER work as a sub agent. Owner decision 2026-12-17.

- Actor name: for role `muse` the recorded actor is always `miu`, also when the token is named `muse` (set once in
  `call_tool`). Lucy stays `lucy`. Old rows are not rewritten. The /events author filter lists `miu` and `lucy` separately.
  Questions Miu asks keep the agent `muse` (the 질문함 chips use it).
- Miu may: read tools, `claim_event`, `append_note`, `create_task` (triage now/later/prep), `update_task`, `answer_question`,
  `close_task`, `report_event`, `escalate_to_lucy`, `escalate_event_to_lucy`, `ask_lucy`, `report_usage` (own), `get_ops_rules`.
- Miu may not: `ask_owner`, `withdraw_owner_question` (403); `create_task` with `owner_only=true` or priority `top` (403);
  `update_task` with priority `top` (403, body change stays blocked). `report_event` kinds for Miu: `pr_merged`, `pr_closed`,
  `deploy`, `ci`, `task_closed`, `question_answered`, `plan_approved`, `routine_failed`, `other`; `cloudflare`, `priority_work`,
  `gbrain`, `repo`, `save`, `runner` give 403. Hermes keeps `ci`, `question_answered`, `routine_failed`, `other`.
- Lucy only: `ask_owner`, owner-only tasks, high-risk / auth / token / scope / Dockerfile merges, external accounts (Cloudflare).
- Ops rules: one document "FIXER 운영 규칙" in `kv` key `ops_rules`. `get_ops_rules` (no arguments; muse, hermes and Lucy-level
  tokens; Lara, motoko, eyes get 403) returns `text`, `updated_at`, `updated_by`; with nothing stored it returns the default
  from `synology/app/ops_rules_default.md`. `set_ops_rules(text)` (max 20000 characters) is Lucy only and writes one 문서함
  entry. The /hermes page shows the document read-only.

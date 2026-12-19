# Hermes for FIXER (deploy kit)

Hermes Agent (Nous Research, open source) does the simple, repeated FIXER work first.
Lucy wakes only for exceptions.
This kit was written against the Hermes docs of **v0.23.6** (released 2026-12-01).

## What Hermes can and cannot do

Hermes uses its own FIXER token (`FIXER_HERMES_TOKEN`). FIXER limits it on the server:

| Hermes can | Hermes cannot |
|---|---|
| list_tasks, get_task (personal tasks only) | see company tasks |
| list_questions (to Lucy), answer_question (close only) | follow_up, escalate, to=owner |
| create_task (triage is always now, personal lane) | update_task, close_task, resend_task, approve_plan |
| report_event (kinds: ci, question_answered, routine_failed, other) | report merge, deploy, repo events |
| escalate_to_muse, escalate_to_lucy | ask_owner, withdraw_owner_question, report_usage, delete, repo settings |

The Hermes token does not work on the `/api/` routes.

## API_SERVER_KEY

`API_SERVER_KEY` is the Hermes API server key. It is the same value as `FIXER_HERMES_API_KEY` in the FIXER `.env`.
Set it in the Hermes `data/.env` on the NAS (it wins over the `.env` next to the compose file). FIXER uses it read-only to list recent sessions. Do not write the value in this repository.

## Steps (you run these by hand)

1. **FIXER side first.** In the FIXER `.env` set:
   - `FIXER_HERMES_TOKEN` = a new long random value (not Lucy's token).
   - `FIXER_HERMES_WEBHOOK_SECRET` = a new long random value.
   - `FIXER_HERMES_WEBHOOK_URL` = `http://127.0.0.1:8644/webhooks/fixer`
   - `FIXER_QUESTION_ROUTE` = `hermes` (leave it empty or `lucy` to keep Lucy-only).
   - Optional: `FIXER_HERMES_TIMEOUT_MIN` (default 10).

   Rebuild and restart FIXER so it reads the new values.
2. Copy the folder `deploy/hermes/` to `/volume1/docker/hermes/` on the NAS (File Station).
3. In `/volume1/docker/hermes/`, copy `.env.example` to `.env`. Fill every key that is not marked optional.
   Use the same `FIXER_HERMES_TOKEN` and webhook secret as in step 1.
   Hermes runs on the NAS host network, so use the loopback URL `FIXER_URL=http://127.0.0.1:8830`. The model base URL is no longer in `.env`: it is fixed in `config.yaml` as `http://127.0.0.1:3001/v1`.
4. Open **Container Manager** > **Project** > **Create**.
   - Project name: `hermes`.
   - Path: `/volume1/docker/hermes`.
   - Source: use the existing `docker-compose.yml`.
   - Start the project. The first start pulls the image `nousresearch/hermes-agent`.
5. Check the logs in Container Manager (Container > hermes > Log). There must be no error about `config.yaml`.
6. Check the webhook: on the NAS run `curl http://127.0.0.1:8644/health`. The Hermes docs say the answer is `{"status": "ok", "platform": "webhook"}`.
7. Test: in FIXER, make one easy question (ask_lucy, for example "where is the log file?"). Hermes must answer it, or send it to Muse with `escalate_to_muse`. Hermes uses `escalate_to_muse` for every question it cannot answer, including merge, deploy, account or permission items; Muse decides whether Lucy must do it (a Hermes `escalate_to_lucy` call is sent to Muse when Muse is set up). If it does nothing for 10 minutes, the question goes to Lucy.

## Files

| File | Use |
|---|---|
| `docker-compose.yml` | The Hermes container. No Docker socket mount, no privileged mode. |
| `.env.example` | All values. Every key has a comment above it. |
| `config.yaml` | Model endpoint, FIXER as MCP server, webhook route, built-in tools turned off. |
| `SOUL.md` | The persona: what Hermes may answer and what it must escalate. Korean. |

`SOUL.md` is mounted read-only. `config.yaml` is writable because Hermes migrates its schema at start (it adds `_config_version`). Edit both in the folder, then restart the project.
Do not run a second Hermes gateway container on the same `data/` folder.

## Model

- Default: your FreeLLMAPI on the NAS. The base URL is fixed in `config.yaml` (`model.base_url`; edit it there to change the endpoint). The model name is `HERMES_MODEL_NAME` in `.env`: Hermes docs give no default name, so it is not invented here. To change the model, edit `.env` (or `model.default` in `config.yaml`), or use the `/model` command in chat. It is a cheap model, so keep Hermes' job simple.
- Optional paid model: fill `HERMES_PAID_BASE_URL` and `HERMES_PAID_API_KEY`. Switch in Telegram or chat with `/model custom:paid:<model name>`.

## Telegram (optional)

Fill `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_USERS` in `.env`, then restart. Only the listed user ids can talk to the bot.

## If something does not work

- **Webhook answers 401 or 404.** The secret in the two `.env` files is not the same, or the clock of the NAS and the container differ by more than 300 seconds.
- **No answer from Hermes.** After 10 minutes FIXER sends the question to Lucy by itself. Check the Hermes log for the MCP connection.
- **Check which tools are off.** Run `hermes tools` inside the container. The built-in tools `terminal`, `file`, `browser`, `web`, `search`, `vision`, `cronjob`, `delegation` must be off (set by `agent.disabled_toolsets`).
- **Update Hermes.** Pull the new image and restart the project in Container Manager. Pin `HERMES_IMAGE_TAG` if you want a fixed version.
- **Hermes log shows a model connection error.** Check `curl http://127.0.0.1:3001/api/ping` on the NAS. Check that `model.base_url` in `config.yaml` ends with `/v1` and that `HERMES_MODEL_API_KEY` is a FreeLLMAPI key.
- **Port 8644 answers from another PC.** The `host` line under `platforms.webhook.extra` in `config.yaml` did not take effect. Block 8644 in the DSM firewall.

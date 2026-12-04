# fixer

Fixer The Tachicoma

Fixer is an app. Its nickname is Tachikoma (타치코마).
Version 0.2.0 has config, masked logging, `fixer check`, `GET /health`, a task API, and a web UI.
Tasks live in SQLite. MCP, job dispatch, wake calls, and imports come in later jobs.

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

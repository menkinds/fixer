# fixer

Fixer The Tachicoma

Fixer is an app. Its nickname is Tachikoma (타치코마).
This is step 1: a skeleton. It has config, masked logging, `fixer check`, and `GET /health`.
The API, MCP, web UI, and job dispatch come in later jobs.

## Install

Use Python 3.12.

    pip install -e "synology[dev]"

## Test

    pytest

## Check the settings

    fixer check

The command prints setting names and `OK`. It never prints values.
It does not use the network. It does not write files.

## Run the health endpoint

    fixer serve
    curl -i http://127.0.0.1:8830/health

The default host is `127.0.0.1`. The default port is `8830`.
Copy `synology/.env.example` to `.env` to set values. Do not commit `.env`.

## Docker

All NAS files are in `synology/`: `Dockerfile`, `docker-compose.yml`, `.env.example`, and the `fixer/` package.
Copy `synology/` onto `/volume1/docker/fixer`. Do not edit the compose file on the NAS.

    cd /volume1/docker/fixer
    cp .env.example .env      # set DATA_HOST_DIR
    docker compose build
    docker compose up -d

The service uses `network_mode: host`. It listens on `127.0.0.1:8830`.
`DATA_HOST_DIR` mounts at `/data`. `APP_DATA_HOST_DIR` (default `./app-data`) mounts at `/app-data`. SQLite data goes to `/app-data`.
Updates use the nas-runner task `bot-update-fixer`. The app has no update feature.

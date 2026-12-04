# fixer

Fixer The Tachicoma

Fixer is an app. Its nickname is Tachikoma (타치코마).
This is step 1: a skeleton. It has config, masked logging, `fixer check`, and `GET /health`.
The API, MCP, web UI, and job dispatch come in later jobs.

## Install

Use Python 3.12.

    pip install -e ".[dev]"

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
Copy `.env.example` to `.env` to set values. Do not commit `.env`.

## Docker

    docker build -t fixer .
    docker run --rm -p 127.0.0.1:8830:8830 -v fixer-data:/app-data fixer

SQLite data goes to `/app-data`.
A compose draft is in `synology/docker-compose.yml`.

# KNX-Visu

Self-hosted KNX visualisation in one Docker container. Target: Unraid behind Nginx Proxy Manager.
Setup must work without programming knowledge and without editing configuration files.

## Working rules

- Work milestone by milestone (9 in total). After each one, tests and the Docker build must pass.
- UI texts are German and live in `frontend/src/locales/de.json`. Panel texts live in the panel
  templates and scripts. Code, comments and commit messages are English.
- Bigger dependency updates and new major versions need the owner's approval.
- Check versions, APIs and licences in the library's own documentation.
- Never commit real project files, `.knxkeys`, keys or databases.

## Architecture

- `backend/app`: FastAPI, one process. It owns the bus connections and all live values.
  - `config.py`: process settings from the environment. User settings belong in the database.
  - `deps.py`: sessions and access. Every protected route uses one of these dependencies.
  - `network.py`: who is calling. Forwarded headers count only from trusted proxies.
  - `remote_access.py`: the domain, the confirmed proxies and the connection test. `app.state.settings` is replaced
    when they change, so always read it from there. `api/access.py`: the assistant for it.
  - `two_factor.py`: codes and recovery codes. `api/two_factor.py`: setting it up for the own account.
  - `middleware.py`: body limit, CSRF check, security headers.
  - `drivers/`: `base.py` is the contract, `simulator.py`, `knx.py`, `mqtt.py`,
    `home_assistant.py` and `modbus.py` the drivers. See `docs/treiber.md`.
  - `driver_setup.py`: starts the drivers configured in the database.
  - `drivers/knx_dpt.py`: the only place that translates between KNX data types and app values.
  - `drivers/mqtt_codec.py`: the same for MQTT messages. `mqtt_discovery.py`: devices that announce themselves
    like for Home Assistant. `api/mqtt.py`: setup, search and datapoints.
  - `drivers/home_assistant_codec.py`, `home_assistant_devices.py` and `api/home_assistant.py`: the same for Home
    Assistant. `found_devices.py` and `api/found.py` are shared by both searches.
  - `drivers/modbus.py` polls devices with Modbus TCP and never writes. `modbus_client.py`: the protocol,
    `sunspec.py`: inverters, batteries and smart meters. `modbus_devices.py`: which values they offer.
    `api/modbus.py`: devices, search and single registers. `frontend/src/registers.ts` reads address lists.
  - `secret_box.py`: encrypts credentials. They go into `DriverInstance.secrets`, never to the browser or a log.
  - `api/knx.py`: KNX setup, search, connection test, bus monitor and datapoints.
  - `live.py`: the hub with all readings. Memory only, event loop only. Only drivers change a reading.
  - `devices.py`: the kinds of devices and which datapoints each takes. `device_suggestions.py` guesses
    devices from an ETS project or from names, the admin confirms.
  - `plans.py`: floor plans and their symbols. Accepts PNG and JPEG only and writes them anew. Pictures
    live in the database. `api/plans.py`: editing them, with a draft and a published version.
  - `api/home.py`: one view with its rooms, devices and published plans. `api/rooms.py`: managing them.
  - `access.py`: what a view shows, and which datapoints a user may see and operate. Nothing else decides this.
  - `api/views.py`, `api/users.py`: managing views and users. Routers that change what somebody may see depend on
    `announce_change`, so open connections read their rights again at once.
  - `api/live.py`: WebSocket `/api/live`. Values out, commands in, session checked again on every
    command and heartbeat.
  - `activity.py`: the log of who operated what. Commands are recorded in `api/live.py` and `panel/pages.py`.
  - `schedules.py`: commands at a time or with the sun (`sun.py`). Missed ones are never made up for.
    `place.py`: time zone and position of the house. `api/schedules.py`: managing both.
  - `history.py`: samples of measuring devices every minute, summed up in steps, and what the diagrams show.
    `api/history.py`: reading them, only for who may see the device.
  - `backup.py`: the encrypted backup file and restoring. `api/backup.py`: stops the drivers, swaps, starts again.
  - `api/guide.py`: what is left to set up after the first account.
  - `panel/`: server-rendered pages for old wall panels, separate from React. `pages.py` has pages, status and
    commands, `status.py` puts the status into words by the same rules as `src/home.ts`: change both together.
    `api/panels.py`: managing them. The key of a panel must never reach a log, so it is not in WebSocket paths.
    `icons.json` is a copy of `frontend/src/icons.json`.
  - `knx_project.py`: reads uploads, starts the importer for `.knxproj`. `knx_import.py`: compares and takes over.
- `importer/`: separate GPL-2.0-only program for `.knxproj`, see its README. The only contact is its JSON output.
- `frontend/`: React, TypeScript, Vite. `src/live.tsx` holds the live connection,
  `src/home.ts` decides what a device shows and sends, `src/command.ts` tracks a pending command,
  `src/color.ts` converts colors and `src/views/DeviceControls.tsx` has the controls of an open device,
  `src/schedule.ts` what a schedule can send and how it reads.
  `src/curve.ts` and `src/views/HistoryChart.tsx` draw the diagrams, without a library. `src/editor.ts` holds
  the steps of the plan editor (undo, copy), `src/plans.ts` zooming and the way from rooms to plans.
  `src/views/Main.tsx` is the frame around the pages for PC, tablet and phone, `src/screen.ts` decides which one
  and with what the app opens. `public/sw.js` only shows an offline notice, it must never keep pages or values.
  `src/picture.ts` turns SVG and PDF into a picture in the browser, before the upload.
- `/data`: database and backups. Nothing else is persistent.

Rules that every milestone must keep:

- A device exists once and binds to neutral data points, never to group addresses.
- Write and status addresses are separate. Never show a sent value as the status.
- Commands during a lost connection are refused, never queued. xknx's own reconnect and telegram queue would
  send later, so `knx.py` uses neither.
- Users receive only values from views they were granted, also over WebSocket.
- `xknxproject` is GPL-2.0-only and must not be imported by the app. It runs as its own program
  in its own virtual environment and hands over a simple JSON file.

## Commands

```sh
cd backend
uv sync && uv sync --project ../importer   # the tests run the importer
uv run pytest
uv run ruff format . ../importer && uv run ruff check . ../importer && uv run mypy

cd frontend
npm ci
npm run lint && npm run build && npm test
npm run e2e        # needs `npm run build` first, starts its own backend on port 8099, a fake KNX gateway, MQTT broker, Home Assistant and Modbus
npm run dev        # expects a backend on port 3004

docker build -t knx-visu:test . && docker/smoke-test.sh knx-visu:test
```

Backend for development:
`KNXVISU_DATA_DIR=../data uv run uvicorn --factory app.main:create_app --port 3004 --reload`

## Database

- Models in `models.py`, migrations in `app/migrations/versions`, numbered `0001`, `0002` and so on.
- `migrate()` runs at start and copies the database to `/data/backups` before every migration.
- `test_models_match_migrations` fails when a model change has no migration.

## Panel pages

`/panel` must run in Chromium 40: ES5, no flex, grid or CSS variables required, no animation, no service
worker. `panel-es5.test.ts` checks this. `/panel` is reachable only directly from the local network;
any request with a forwarding header is refused.

## Versions and releases

- `version.txt` is the only source of the version. Release Please changes it, never edit it by hand.
- Conventional Commits. Pull requests are squash-merged, so the PR title decides:
  `fix:` raises 0.0.x, `feat:` raises 0.x.0. Before 1.0.0 a breaking `feat!:` also raises 0.x.0.
- Version 1.0.0 and every later major version need the owner's approval.
- Details: `docs/releases.md`.

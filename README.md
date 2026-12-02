# ismygem.online
Source code for the site at [ismygem.online](https://ismygem.online), an uptime monitor for the Gemini protocol

## Development

Dependencies are managed with [pipenv](https://pipenv.pypa.io/en/latest/). Make sure you are using Python 3.11, then run:

```bash
pipenv install
```

It will create a virtual env for you automatically and install the dev and prod dependencies. If you need to run a command using the Python dependencies or a binary provided by one of the Python packages, prefix it with `pipenv run`:

```bash
pipenv run pytest
```

## Tests
Tests are written in Python `unittest` style, and executed using the `pytest` harness. They are located next to the file under test as a `foo_test.py` file. To run the tests:

```bash
pipenv run pytest
```

## Deployment

Deployment is done to [fly.io](https://fly.io/). Continuous deployment is triggered by pushing to the github repo ([https://github.com/audiodude/ismygem.online](https://github.com/audiodude/ismygem.online)), which will automatically trigger deployment of the [Celery](https://docs.celeryq.dev/en/stable/index.html) workers and the web app.

The worker app (`fly.worker.toml`) runs two process groups: `worker` (executes checks and sends email) and `beat` (fires scheduled checks via [RedBeat](https://github.com/sibson/redbeat)). Run exactly one `beat` machine.

The schema lives in `db/schema.sql` and is not migrated automatically. Databases created before `first_failure_timestamp` was made nullable need:

```sql
ALTER TABLE schedules MODIFY first_failure_timestamp TIMESTAMP NULL DEFAULT NULL;
```

## Architecture

The backend is written as a Python [Flask](https://flask.palletsprojects.com/en/3.0.x/) app. The frontend is written in [Vue 3](https://vuejs.org/) using the options API, and bundled with [Vite](https://vitejs.dev/) using [create-vue](https://github.com/vuejs/create-vue). CSS is implemented with [Tailwind](https://tailwindcss.com/).

Periodic checking is done with Celery, using a [Redis](https://redis.io/) instance (provided by [Upstash](https://upstash.com/) and integrated into fly.io) as the broker, result backend, and RedBeat schedule store. A failing site gets one email when it first fails; no more until it recovers and fails again.

### Schedule API

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/api/v1/schedule` | JSON `{email, url, every_secs}` (`gemini://` URL, 60–3600 secs). Emails a manage link containing the schedule id. 204. |
| `GET` | `/api/v1/schedule/<id>` | `{id, email, url, every_secs, running, failing_since}` |
| `POST` | `/api/v1/schedule/<id>/start` | Starts periodic checks. Returns the schedule. |
| `POST` | `/api/v1/schedule/<id>/stop` | Stops periodic checks. Returns the schedule. |
| `DELETE` | `/api/v1/schedule/<id>` | Stops and deletes. 204. |

The id is the only credential: anyone with it can manage the schedule.

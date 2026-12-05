# Budget API

Flask backend for tracking planned vs. actual monthly spending. Each user
registers, logs in, and manages their own monthly budgets.

Live URL: https://budget-api-3ftq.onrender.com

## Setup

1. Clone the repo and enter it:
   `git clone https://github.com/Rainboi69/budget-api.git && cd budget-api`
2. Create and activate a virtual environment:
   `python -m venv venv` then `source venv/Scripts/activate` (Git Bash on Windows) or `source venv/bin/activate` (macOS/Linux).
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in the values (see Environment variables).
5. Create the database tables: `flask db upgrade`

## Run

`flask run --debug`, then visit http://127.0.0.1:5000/

## Environment variables

| Name | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | Yes | Flask secret key. The app will not start without it. |
| `JWT_SECRET` | No | Signs login tokens. Falls back to `SECRET_KEY`. |
| `JWT_EXPIRES_MINUTES` | No | How long a login token lasts, in minutes. Defaults to 60. |
| `DATABASE_URL` | Production only | Database connection string. Development falls back to `sqlite:///dev.db`. |
| `TEST_DATABASE_URL` | No | Test database. Defaults to in-memory SQLite. |
| `APP_ENV` | No | Which config to load: `development` (default), `testing` or `production`. Docker Compose sets `production`, which requires `DATABASE_URL`. |

## API endpoints

| Method | Path | Access | Success |
|---|---|---|---|
| POST | `/auth/register` | Public | 201 |
| POST | `/auth/login` | Public | 200 |
| GET | `/auth/profile` | Logged-in | 200 |
| POST | `/budgets` | Logged-in | 201 |
| GET | `/budgets` | Logged-in | 200 |
| GET | `/budgets/{id}` | Owner only | 200 |
| PATCH | `/budgets/{id}` | Owner only | 200 |
| DELETE | `/budgets/{id}` | Owner only | 204 |

Send the token from login as `Authorization: Bearer <token>`.
Errors: 400 bad input, 401 missing or invalid token, 403 not your budget, 404 not found, 409 email already registered.

## Project structure

- `app/__init__.py`: `create_app(config_name)` application factory
- `app/config.py`: development, testing and production config classes
- `app/extensions.py`: `db` and `migrate`
- `app/models.py`: `User` and `Budget` models
- `app/routes.py`: `api` blueprint with auth and budget endpoints
- `migrations/`: database migration history
- `wsgi.py`: entrypoint

## Database & migrations

The schema is managed with Flask-Migrate. The migration files are committed in `migrations/`, so a fresh clone does not need `flask db init`.

- **First-time setup:** run `flask db upgrade`. This creates the `user` and `budget` tables.
- **Where the data lives:** in development, the database is a local SQLite file in `instance/` (ignored by Git). In production it comes from `DATABASE_URL`.
- **After changing a model:** run `flask db migrate -m "describe the change"`, review the new file in `migrations/versions/`, then run `flask db upgrade` and commit the migration.

## Security notes

- Passwords are never stored in plain text. `User.set_password` stores a salted scrypt hash (Werkzeug's default), and `User.check_password` verifies against it.
- Each hash starts with `scrypt:` and includes its own random salt, so two users with the same password get different hashes.
- `User.to_dict()` leaves out `password_hash`, so a hash never appears in an API response.
- Login returns the same generic `401` for a wrong password or an unknown email.
- Tokens are signed with `JWT_SECRET` and expire after one hour.

## Run with Docker (recommended)

Requires Docker Desktop (or Docker Engine with the Compose plugin).

1. Clone the repo and enter it:
   `git clone https://github.com/Rainboi69/budget-api.git && cd budget-api`
2. Start the app and a Postgres database:
   `docker compose up --build`
3. Wait for the log line `Listening at: http://0.0.0.0:8000`, then, in a second terminal, check it:
   `curl http://localhost:8000/health`
4. In the same second terminal, register a user and log in (the login response contains a token):
   `curl -s -H "Content-Type: application/json" -d '{"email":"you@example.com","password":"CheckPass123!"}' http://localhost:8000/auth/register`
   `curl -s -H "Content-Type: application/json" -d '{"email":"you@example.com","password":"CheckPass123!"}' http://localhost:8000/auth/login`
5. Stop it with Ctrl+C in the first terminal, then `docker compose down` (add `-v` to also delete the database volume).

The compose file runs database migrations automatically on startup. Set your own secret with `SECRET_KEY=your-long-random-string docker compose up --build`. If you don't, a throwaway local default is used, which is fine for trying it out but not for a real deployment.

## Auth test evidence

Run against the local server (`flask --app wsgi.py run`).

- **Hash-only storage:** registering `hash-test@example.com` returns 201. In `flask --app wsgi.py shell`, `password_hash` starts with `scrypt:` and the plaintext password is not in it.
- **Wrong password:** `POST /auth/login` with a wrong password returns 401, `{"error":"invalid email or password"}`.
- **Unknown email:** returns the same 401 and message, so the response doesn't reveal which emails exist.
- **Correct password:** returns 200 with a token.

## Budget ownership test evidence

Run against the local server with two users.

- **Owner comes from the token:** `POST /budgets` as Bob with `"user_id": 7` in the body returns 201, and the budget appears only in Bob's list. The `user_id` in the body is ignored.
- **Create returns the record:** the 201 response contains the new budget (`id`, `month`, `planned`, `actual`, `difference`).
- **Lists are scoped to the caller:** `GET /budgets` as Bob returns only Bob's budget. The same request as Alice returns only Alice's budgets and does not include Bob's.

## Budget read and error test evidence

Run against the local server with two users.

- **Owner reads own budget:** `GET /budgets/3` as the owner returns 200 with the budget.
- **Missing budget:** `GET /budgets/9999` returns 404, `{"error":"budget not found"}`.
- **Another user's budget:** `GET /budgets/3` as a different user returns 403, `{"error":"forbidden"}`.
- **Order of checks:** a missing id returns 404 first, then ownership is checked and returns 403.

## Budget update and delete test evidence

Run against the local server with two users.

- **Update persists:** `PATCH /budgets/4` as the owner with `{"planned":1500,"actual":1000}` returns 200 with the updated budget. A following `GET` returns the same values.
- **Bad input:** a non-numeric value returns 400, `{"error":"planned and actual must be non-negative numbers"}`. An empty body returns 400, `{"error":"provide planned and/or actual"}`.
- **Missing id:** `PATCH /budgets/9999` returns 404, `{"error":"budget not found"}`.
- **Delete removes the row:** `DELETE /budgets/<id>` as the owner returns 204 with no body. A following `GET` and a second `DELETE` both return 404.
- **No authorization gap:** another user's `PATCH` and `DELETE` on the owner's budget both return 403, `{"error":"forbidden"}`, and the budget is unchanged.

## Error handling test evidence

Run against the local server.

- **Unknown URL:** `GET /nope` returns 404 with `Content-Type: application/json` and `{"error":"not found"}`. Before the handler it returned Flask's HTML page.
- **Wrong method:** `DELETE /health` returns 405 with `{"error":"method not allowed"}` and an `Allow` header.
- **Bad JSON:** `POST /auth/login` with malformed JSON returns 400, `{"error":"JSON body required"}`.
- **Route-level errors are unchanged:** a missing budget still returns 404, `{"error":"budget not found"}`.

## Pagination

`GET /budgets` returns one page of the caller's budgets, ordered by id, oldest first.

- `page` (default 1) and `per_page` (default 10, maximum 50) must be positive integers. Anything else returns 400, `{"error": "..."}`.
- Response: `{"items": [...], "page": 1, "per_page": 10, "total": 2, "pages": 1}`. `total` counts only the caller's budgets.
- A page past the end returns 200 with `"items": []`.

### Pagination test evidence

Run against the local server with two users.

- `GET /budgets?page=1&per_page=1` returns budget 4, and `page=2` returns budget 3, with `pages` 2.
- `GET /budgets?page=99&per_page=1` returns 200 with `"items": []`.
- `page=abc`, `page=0`, and `per_page=51` each return 400.
- A second user's list contains only their own budget.

## Running the tests

Install the dev requirements and run pytest:

    pip install -r requirements-dev.txt
    pytest -q

The tests use an in-memory SQLite database (the testing config), so they never touch development or production data. They cover amount validation, 401 vs 403, ownership (a non-owner's GET, PATCH and DELETE are refused and nothing changes), pagination, and the admin route.

## Known limitations

This is a learning project, and these are deliberate tradeoffs I know about:

- No rate limiting on login, so repeated password guesses are not throttled. A production version would add it, for example with Flask-Limiter.
- Tokens cannot be revoked. There is no logout or token blacklist, so a token stays valid until it expires (60 minutes by default, set by JWT_EXPIRES_MINUTES).
- Registering with an email that already exists returns 409, which reveals that the email has an account.
- Requesting a budget that does not exist returns 404, while one owned by someone else returns 403. This lets a logged-in user tell which budget ids exist. I kept the distinction on purpose so clients get accurate errors.
- The live app runs on Render's free tier, so the first request after a period of inactivity can take about 30 seconds while it wakes up.

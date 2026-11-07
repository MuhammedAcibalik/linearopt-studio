# Development setup

Use the existing checkout on `dev/phase-1-1-hardening`. Do not regenerate the
application or create another worktree for cloud setup. The API includes the
durable worker; no separate queue service is required.

## Tools and dependencies

- Python 3.11 (validated with 3.11.17).
- Node.js (validated with 24.22.1), Yarn Classic 1.22.22.
- MongoDB (validated with 8.0.34).

From the repository root:

```sh
uv venv --python 3.11 backend/.venv
uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
uv pip check --python backend/.venv/bin/python
cd frontend
yarn install --frozen-lockfile --non-interactive
```

`backend/requirements.in` lists the direct application and test dependencies;
`backend/requirements.txt` pins their complete dependency closure. To refresh
the latter deliberately, run `uv pip compile requirements.in --no-header
--no-annotate --output-file requirements.txt` from `backend/` and review the diff.
Existing runtime, OR-Tools, HiGHS and Protobuf versions were retained.

The old backend list also contained unused scaffold integrations:
`emergentintegrations==0.2.2` is unavailable from public PyPI, and Google's unused
Generative Language package requires Protobuf below 6, conflicting with the
solver environment's pinned Protobuf 6. The runtime/test dependency closure
omits those integrations and the unused custom LiteLLM wheel. No application
module imports them. RSA verification's `cryptography` dependency is explicitly
included through `PyJWT[crypto]`.

Frontend Emergent overlay and visual-edit packages remain pinned in the
original manifest and lockfile. They install successfully when
`assets.emergent.sh` is allowed. The supported `DISABLE_EMERGENT_OVERLAY=true`
option disables the development overlay without changing dependencies.

## Configuration

Supply these variables through secure environment settings, never tracked
`.env` files or command-line literals containing credentials:

| Variable | Purpose |
| --- | --- |
| `MONGO_URL` | MongoDB connection; local development can use `mongodb://127.0.0.1:27017` |
| `DB_NAME` | Existing development database name |
| `CORS_ORIGINS` | Comma-separated frontend origins, including the local frontend origin |
| `REACT_APP_BACKEND_URL` | Browser-reachable backend base URL; locally `http://127.0.0.1:8000` |
| `CLERK_PUBLISHABLE_KEY` | Complete Clerk Development publishable key |
| `CLERK_SECRET_KEY` | Complete Clerk Development secret key from the same instance |

Check only presence and format, never print keys. A truncated key containing a
Unicode ellipsis is not usable. A nonempty value can enable `/api/clerk/config`
without proving that the backend can authenticate with Clerk.

Cloud outbound access needs `api.clerk.com`, the actual Development frontend
hostname encoded in the publishable key, and `assets.emergent.sh` for the
frontend packages. Production Clerk relay deployments also use
`frontend-api.clerk.dev`. Optional Google fonts and Emergent telemetry can be
blocked independently of the core application. Preserve existing network rules,
proxy configuration, CA trust and artifact verification.

For Chromium behind the managed TLS proxy, import the current platform-provided
CA into the user's NSS trust database if needed. Use the managed runtime's
permission flow for writes outside the checkout; never disable certificate
verification. Do not put proxy certificates or browser authentication artifacts
in the repository.

## Start and verify

Start or reconnect the configured MongoDB service, preserving its existing data
volume. Do not remove containers, drop databases or replace user data during
setup. With variables available, start the API from `backend/`:

```sh
.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000 --no-access-log
```

In another terminal, start the frontend from `frontend/`:

```sh
BROWSER=none HOST=127.0.0.1 PORT=3000 DISABLE_EMERGENT_OVERLAY=true yarn start
```

`/api/health` must return HTTP 200 and `status=ok`, including a real MongoDB ping.
Check `/api/openapi.json`, CORS for the frontend origin, and HTTP 401 on protected
routes without a token. Inspect only the enabled/presence fields of
`/api/clerk/config`; do not dump its publishable-key value into logs.

From `frontend/`, run `yarn build` for the production bundle. In a browser, check
that Clerk's real sign-in form loads, establish a Development session, and
verify the protected app loads its backend workspace. An HTTP 200 response,
successful compilation, or Clerk configuration's enabled flag does not prove
successful user authentication. Do not bypass Clerk or substitute mocked users
for this check. Use a dedicated Development test account; never print session
JWTs, sign-in tickets or passwords.

From `backend/`, run the existing optimizer suite:

```sh
.venv/bin/python -m pytest tests/test_optimization.py -q
```

Keep the two xdist workers configured in `pytest.ini`. Adapter/objective skips
are intentional and must be reported separately. The older authenticated E2E
scripts hardcode `/app` paths and print test tokens through their helper; do not
run those helpers in shared logs. Porting that suite is a separate task.

Before committing, inspect `git status --short --untracked-files=all`. Commit
only reviewed setup files, with no credentials, browser profiles, data dumps,
or generated build artifacts. Keep `main` unchanged.

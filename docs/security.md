# Security

DataGuard protects every API endpoint with a login and role-based access control. Only
`GET /health` and `POST /auth/token` are open.

## Roles

| Role | Who | What they do |
|---|---|---|
| Admin | runs the installation | creates users, changes roles, deactivates users |
| Ontology Curator | owns the domain knowledge | proposes, approves, rejects and publishes ontology changes; activates versions |
| Analyst | checks datasets | uploads datasets, proposes and confirms mappings, runs assessments, deletes own runs |
| Viewer | reads results | reads datasets, runs, reports, ontology changes and versions |

## Access matrix

| Action | Admin | Ontology Curator | Analyst | Viewer |
|---|---|---|---|---|
| Manage users | ✓ | | | |
| Propose, approve, reject, publish ontology changes; activate versions | | ✓ | | |
| Upload datasets, propose and confirm mappings, run and explain assessments, delete own runs | | | ✓ | |
| Read datasets, runs, reports, ontology versions | ✓ | ✓ | ✓ | ✓ |

The matrix is written once, as data, in
[`services/security/permissions.py`](../src/dataguard/services/security/permissions.py). It is
enforced in one place, [`api/security.py`](../src/dataguard/api/security.py): every endpoint
declares the one action it needs, and a single FastAPI dependency checks the token, loads the
user and looks the action up in the matrix. A test calls every endpoint with every role and
compares the answer with the matrix; another test fails if an endpoint is added without an action.

The user interface does not have its own rules: `GET /auth/me` returns the actions of the logged-in
user, the pages show only the buttons for those actions, and the API checks every call again.

The roles are separated on purpose: an Admin manages people but cannot change the ontology or the
data, so one stolen account never gives every power.

## Users and passwords

- Passwords are hashed with **bcrypt** (a random salt per password, 2^12 rounds). Only the hash is
  stored; passwords are never logged or returned by the API.
- A password has 10 to 72 characters (bcrypt ignores anything after 72 bytes).
- A deactivated user cannot log in, and their existing tokens stop working at once.
- The last active Admin cannot be deactivated or given another role.
- **First Admin:** at start-up, when there is no user at all, an Admin is created from
  `DATAGUARD_ADMIN_USERNAME` and `DATAGUARD_ADMIN_PASSWORD`. When a user exists, these variables
  are ignored.

## Tokens

`POST /auth/token` (OAuth2 password flow, form fields `username` and `password`) returns a
**JSON Web Token**. Send it with every call: `Authorization: Bearer <token>`.

A token has three base64url parts separated by dots:

1. **Header:** `{"alg": "HS256", "typ": "JWT"}`.
2. **Payload:** `sub` (the user name), `role`, `iat` (issued at) and `exp` (expires at).
3. **Signature:** HMAC-SHA256 of the first two parts, made with a secret only the server knows.

- Tokens expire after 30 minutes (`DATAGUARD_TOKEN_MINUTES`); then the user logs in again.
- Only HS256 is accepted, so a token with `"alg": "none"` or another algorithm is refused.
- The role is always read again from the database; the role in the token is informative only.
- The secret comes from `DATAGUARD_JWT_SECRET`. The API **refuses to start** when it is missing, a
  default value such as `replace-me`, or shorter than 32 characters. For local development only,
  `DATAGUARD_INSECURE_DEV_SECRET=true` lets it start with a random secret for that run.

## Threats covered

| Threat | Protection |
|---|---|
| Stolen password database | Only bcrypt hashes are stored; each has its own salt and is slow to attack. |
| Guessed passwords | Minimum length; bcrypt makes every guess slow; the same answer and about the same time for a wrong name and a wrong password. |
| Guessed or forged token | The signature needs the server's secret (at least 32 characters, never the default). |
| Tampered token | Any change to the header or payload breaks the signature, and the token is refused. |
| `alg: none` token | Only HS256 is accepted. |
| Stolen token | It stops working after 30 minutes, or at once when the user is deactivated. |
| Privilege escalation | The role comes from the database, not from the token; one matrix decides every endpoint; only an Admin changes roles; an Analyst can delete only their own runs. |
| Oversized or wrong uploads | Size limit (`DATAGUARD_MAX_FILE_MB`), only `.csv` files that parse, files stored under generated names (a file name can never point outside the data folder), CSV exports protected against spreadsheet formulas. |
| Data sent to the language model | Only column names, ontology labels and comments, the curator's request and at most five **masked** values per column (`2025-03-02` becomes `9999-99-99`, `SPRING25` becomes `aaaaaa99`). To explain a report: its scores, counts, verdicts and names, never a value. The model only proposes: its answers are checked symbolically and, for ontology changes, approved by a curator. |
| False or harmful text from the language model | A summary is shown only when every sentence passes the grounding checks. Text from a model or from the data is shown as plain text: Markdown is escaped in the pages and HTML in the report, so it cannot add a link, a picture or a script. |
| Bad ontology change | Seven symbolic checks, a curator's approval, the checks again before publishing or activating a version, and rollback. |

## Not covered

- HTTPS: run the API behind a reverse proxy that terminates TLS. The Docker setup binds the ports
  to `127.0.0.1` only.
- Token revocation before expiry other than deactivating the user.
- Rate limiting of the login endpoint.

# DataGuard

DataGuard checks the quality of tabular e-commerce data: orders, order items, products, customers,
deliveries and payments. It knows what the data means, because its rules live in a domain ontology
built on [schema.org](https://schema.org) and the [W3C Data Quality Vocabulary](https://www.w3.org/TR/vocab-dqv/).
A negative quantity, for example, is an error on a normal order line but correct on a return.

In the web interface or through the API you can upload CSV files, review a proposed column mapping,
and assess the data. The result has scores, fitness-for-use verdicts, a list of every problem with
its place in the file, a plain-language summary, an HTML report and DQV output.

DataGuard was measured on two public datasets with up to 541,909 rows: see
[docs/evaluation.md](docs/evaluation.md) for the results and the limits.

## How it works

The main idea is simple: **language models may propose, but the ontology decides.** Suggestions such
as "column `dlv_dt` is the delivery date" are always checked by symbolic rules before they are used.

```
UI (Streamlit)  →  API (FastAPI)  →  services  →  adapters (language models, embeddings)
                                              →  repositories (SQLite)
                                              →  domain (plain dataclasses)
```

The ontology is in [`ontology/`](ontology/):

| File | Content |
|---|---|
| `schema_subset.ttl` | the schema.org terms that are reused |
| `dqv_subset.ttl` | the DQV terms that are reused |
| `dataguard.ttl` | new terms, twelve quality constraints (C1–C12), two fitness-for-use profiles, and the synonyms, keys and functional properties used to match columns |
| `competency_questions.md`, `cq/` | questions the ontology must answer, with their SPARQL queries |

Each constraint is data, not code. This one says that a unit price must be greater than 0:

```turtle
dg:C5 a dg:QualityConstraint ;
    dg:onClass schema:OrderItem ;
    dg:onProperty dg:unitPrice ;
    dg:constraintType dg:MinExclusive ;
    dg:value 0 ;
    dg:severity dg:Violation ;
    dg:measuresDimension dg:Accuracy .
```

These constraints are compiled into [SHACL](https://www.w3.org/TR/shacl/) shapes, so a new rule needs no
new code. To see the shapes, run `python -m dataguard.services.shacl_compiler`.

### Proposing a mapping

DataGuard proposes which ontology concept each column stands for:

1. **Neural:** TF-IDF embeddings compare the column name with the labels of every concept. An
   optional language model (Gemini or Qwen) reads the column names and at most five *masked*
   values per column: `CU10` is sent as `aa99`, a date keeps only its format.
2. **Symbolic:** the ontology removes impossible candidates. The values must convert to the range
   of the property; the concept must belong to the main class of the file or to a class linked to
   it; a single-valued property is used once; a column that holds the key of another file becomes
   a link, if the ontology relates the two classes.
3. **Direction of a link:** the file whose values repeat points to the file where they are unique
   (many items, one order). When both sides are unique (one order, one customer number), the data
   cannot tell the direction: the ontology chooses it, and both columns are marked "needs review"
   with the reason. A link is only as certain as the main classes of its two files: when another
   class came close, the link is marked too.
4. **Assignment:** the Hungarian algorithm picks the combination with the best total score.
5. **Review:** every column comes with its scores and the result of each check. Low-confidence
   columns are marked "needs review". You can choose another concept or leave a column unmapped;
   your choice goes through the same checks, and a refused one comes with the reason. A proposal is
   only used after it is confirmed.

### Assessing a dataset

1. **Lift:** every CSV row becomes part of a knowledge graph. Wrong values are kept as they are.
2. **Infer:** rules find facts such as "this item is a return" or "this delivery is late".
3. **Validate:** the graph is checked against the SHACL shapes.
4. **Score:** each violation gets its quality dimension from the ontology; pass rates give a
   score per dimension and an overall score.
5. **Decide:** each fitness-for-use profile gets PASS, WARN, FAIL or NOT ASSESSABLE, with the
   constraints that block it.
6. **Report:** the scores are written in DQV, and the run is saved with an HTML report.

### Explaining a report

A language model can summarise a report in simple English, but it is not trusted:

1. The report becomes numbered **facts**, such as `F1: The overall score is 92.7%.` The facts contain
   no value from the data.
2. The model writes sentences, and each one names the single fact it is about.
3. Six symbolic checks compare every sentence with its fact: numbers with their unit, names of rules
   and columns, concepts, verdicts, and words that change a claim (a negation, "most", "suitable").
   The score and every verdict must be mentioned, so a FAIL cannot be hidden.
4. A refused answer goes back with the reasons, for at most three answers in total. Without a model,
   or when no answer passes, the summary is written from a template with the same facts.

The checks compare numbers, names and fixed word lists. They do not understand free wording such as
"a solid result".

### Refining the ontology

An Ontology Curator asks for a new concept or rule in plain English (a competency question such
as "Which orders were paid by a gift card?"), or sends a column that the matching left unmapped.

1. **Propose:** the language model sees only the nearby part of the ontology, the request, the
   naming rules and masked sample values. It answers with Turtle, a SPARQL query, a positive and a
   negative example graph, and a rationale.
2. **Verify:** seven symbolic checks: syntax, namespace and conventions, reuse of existing terms,
   constraint completeness and compilation, HermiT consistency, the competency question on the two
   examples, and the existing competency questions (regression).
3. **Repair:** failed checks go back to the model, for at most three rounds; then the change is
   rejected with every reason.
4. **Approve and publish:** only a verified change can be approved, and only an approved change is
   published, as a new ontology version. Versions can be compared and rolled back; each run keeps
   the ontology version it was made with.

### Diagrams

[`docs/uml/`](docs/uml/) has 16 PlantUML diagrams: use cases, components and layers, the ontology,
the five workflows and the life cycles of a run and of an ontology change. The rendered images are in
[`docs/uml/png/`](docs/uml/png/), for example [the components](docs/uml/png/component.png) and
[the ontology](docs/uml/png/ontology.png). To render them again with Java:

```powershell
java -jar plantuml.jar -tpng -o png "docs\uml\*.puml"
```

Without Graphviz, add `-Playout=smetana`. CI renders every diagram on each push and fails on a
syntax error.

## Quick start with Docker

The API needs a secret to sign login tokens, and the first Admin. Copy `.env.example` to `.env` and
replace these placeholders (every password has 10 to 72 characters):

- `DATAGUARD_JWT_SECRET`: at least 32 random characters;
- `DATAGUARD_ADMIN_PASSWORD`: the password of the first Admin;
- `DATAGUARD_DEMO_CURATOR_PASSWORD`, `DATAGUARD_DEMO_ANALYST_PASSWORD`,
  `DATAGUARD_DEMO_VIEWER_PASSWORD`: only for the demo.

Then start DataGuard and, if you like, fill it with demo content:

```
docker compose up --build -d --wait
docker compose exec api python scripts/demo_seed.py
```

- User interface: <http://localhost:8501>
- API documentation: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>, for example
  `{"status":"ok","version":"1.0.0","ontology_version":"0.6.0"}`

### Demo accounts

`scripts/demo_seed.py` creates one user per role, uploads a small shop dataset with planted errors,
confirms its mapping and runs one assessment. It never prints a password.

| User | Role | Password in `.env` | What to try |
|---|---|---|---|
| `demo_analyst` | Analyst | `DATAGUARD_DEMO_ANALYST_PASSWORD` | open the assessment; propose a mapping; run a new assessment |
| `demo_curator` | Ontology Curator | `DATAGUARD_DEMO_CURATOR_PASSWORD` | the ontology versions; with a language model, ask for a new rule |
| `demo_viewer` | Viewer | `DATAGUARD_DEMO_VIEWER_PASSWORD` | read the results; nothing can be changed |
| `admin` | Admin | `DATAGUARD_ADMIN_PASSWORD` | create and deactivate users |

What each role may do is described in [docs/security.md](docs/security.md).

## Screenshots

| | |
|---|---|
| ![Assessment](docs/images/assessment.jpg) **Assessment:** score, verdicts and the checked summary | ![Charts](docs/images/charts.jpg) **Details:** score per dimension, problems per rule |
| ![Mapping](docs/images/mapping.jpg) **Mapping:** every column with its confidence and reasons | ![Ontology](docs/images/ontology.jpg) **Ontology:** changes and versions |

## Use the API

The example files in `tests/fixtures/` contain planted errors. Every call needs a login token (see
[docs/security.md](docs/security.md)). With the API running, in PowerShell, the Admin first
creates an Analyst, who then works with the data:

```powershell
$api = "http://127.0.0.1:8000"
function Get-Token($user, $password) {
    (curl.exe -s -X POST "$api/auth/token" -d "username=$user" -d "password=$password" | ConvertFrom-Json).access_token
}
$admin = "Authorization: Bearer " + (Get-Token "admin" "<the admin password from .env>")
'{"username": "ann", "password": "<a password of 10 or more characters>", "role": "analyst"}' | Out-File -Encoding ascii user.json
curl.exe -s -X POST "$api/users" -H $admin -H "Content-Type: application/json" --data "@user.json"

$auth = "Authorization: Bearer " + (Get-Token "ann" "<her password>")
$id = (curl.exe -s "$api/datasets" -H $auth -F "name=shop" -F "files=@tests/fixtures/orders_dirty.csv" -F "files=@tests/fixtures/order_items_dirty.csv" | ConvertFrom-Json).id

# Either let DataGuard propose a mapping (then review and confirm it) ...
curl.exe -s -X POST "$api/datasets/$id/mapping/propose" -H $auth -o proposal.json
# ... or confirm the mapping written by hand:
curl.exe -s -X PUT "$api/datasets/$id/mapping" -H $auth -H "Content-Type: application/json" --data "@tests/fixtures/mapping_synthetic.json"

$run = (curl.exe -s -X POST "$api/datasets/$id/assess" -H $auth | ConvertFrom-Json).id
curl.exe -s -X POST "$api/runs/$run/explanation" -H $auth -o run.json
curl.exe -s "$api/runs/$run/report.html" -H $auth -o report.html
start report.html
```

| Endpoint | Purpose |
|---|---|
| `POST /datasets/{id}/mapping/propose` | propose a mapping, with the reasons of every column; `choices` sets single columns |
| `PUT /datasets/{id}/mapping` | save and confirm a mapping |
| `POST /datasets/{id}/validate` | list the violations |
| `POST /datasets/{id}/assess` | run a full assessment and save it |
| `GET /runs`, `GET /runs/{id}` | list and read runs |
| `POST /runs/{id}/explanation` | write the plain-language summary |
| `GET /runs/{id}/report.html` | the HTML report |
| `GET /runs/{id}/export?format=json\|csv\|ttl` | the summary, the violations or the DQV measurements |
| `POST /ontology/changes`, `POST /ontology/changes/from-column` | propose an ontology change (Curator) |
| `POST /ontology/changes/{id}/approve`, `.../reject`, `.../publish` | decide on a change (Curator) |
| `GET /ontology/versions`, `GET /ontology/versions/diff?from=1&to=2` | list and compare versions |
| `POST /ontology/versions/{n}/activate` | make a version active again (Curator) |

On the dirty files both profiles are FAIL, with blocking constraints such as C5 (2 prices not above 0).
One of the 19 violations of `POST /datasets/{id}/validate`:

```json
{
  "constraint_id": "C10",
  "severity": "Warning",
  "dimension": "Currentness",
  "source_file": "orders_dirty.csv",
  "source_row": 5,
  "value": "2025-03-15T23:59:00",
  "message": "C10 is broken. Rule: A delivery that arrives after expectedArrivalUntil is reported. Such deliveries belong to DeliveryDelay."
}
```

The answer also has a `focus_node`, and a list of links that could not be resolved, such as an item
whose order does not exist.

## Configuration

Only the login secret and the first Admin are needed (see above). Without a language model, the
mapping proposal uses the embeddings and the ontology only, and the summary uses the template.

`.env.example` explains every setting: the language model provider (`fake`, `gemini` or `qwen`),
its key and model name, the weights and limits of the matching, and the weights of the constraints
in the scores. Docker passes the whole `.env` file to the API, so keep only DataGuard settings in it.

Model names change over time, so check the current names in the provider's console. To test the
key and the model name, run this with Docker:

```powershell
docker compose run --rm api python -m dataguard.adapters.llm.check
```

This sends one fixed test question and no data.

## Windows without Docker

You need Python 3.11, and Java 11 or newer for the HermiT reasoner. Everything below, with the
caches and temporary files, stays in one folder on the D: drive. In PowerShell:

```powershell
git clone https://github.com/Yasindu01/dataguard.git "D:\dataguard"
cd "D:\dataguard"

New-Item -ItemType Directory -Force .cache\pip, .cache\tmp
$env:PIP_CACHE_DIR = "$PWD\.cache\pip"
$env:TEMP = "$PWD\.cache\tmp"
$env:TMP = "$PWD\.cache\tmp"

py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[api,ui,dev]"
Copy-Item .env.example .env
```

Replace the placeholders in `.env` (see the quick start). Then start the API and the user interface
in two terminals, and fill in the demo content from a third one:

```powershell
.\.venv\Scripts\uvicorn --factory dataguard.api.app:create_app --env-file .env
```

```powershell
.\.venv\Scripts\streamlit run src\dataguard\ui\app.py
```

```powershell
.\.venv\Scripts\python scripts\demo_seed.py
```

## Checks

```powershell
.\.venv\Scripts\ruff check
.\.venv\Scripts\bandit -r src
.\.venv\Scripts\pytest --cov=src/dataguard
.\.venv\Scripts\pytest -m slow
.\.venv\Scripts\python -m dataguard.services.reasoner
```

`pytest -m slow` checks that 10,000 orders are assessed within 60 seconds. The last command asks
HermiT whether the ontology is consistent. Without Java, the tests that need
HermiT are skipped.

## Example data

[`tests/fixtures/`](tests/fixtures/) has a clean and a dirty version of a small shop dataset.
`expected_violations.json` lists every error planted in the dirty files. `ground_truth/` has the
reference mappings for the two public datasets of the evaluation.

## Licence

[MIT](LICENSE). The changes of each version are in [CHANGELOG.md](CHANGELOG.md).

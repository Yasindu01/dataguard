"""Fills a running, fresh DataGuard with demo users, a dataset and an assessment.

    python scripts/demo_seed.py                                  # local installation
    docker compose exec api python scripts/demo_seed.py          # with Docker

The first Admin (``DATAGUARD_ADMIN_USERNAME``) creates one demo user for each other role. The
passwords come from the environment or from ``.env``, and are never printed. Running the script
again changes nothing that is already there.
"""

import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values

from dataguard.ui.api_client import Api, ApiError, log_in

FIXTURES = Path(__file__).parent.parent / "tests" / "fixtures"
FILES = ("orders_dirty.csv", "order_items_dirty.csv")
MAPPING_FILE = "mapping_synthetic.json"
DATASET_NAME = "Demo shop"
DEMO_USERS = {
    "demo_curator": ("curator", "DATAGUARD_DEMO_CURATOR_PASSWORD"),
    "demo_analyst": ("analyst", "DATAGUARD_DEMO_ANALYST_PASSWORD"),
    "demo_viewer": ("viewer", "DATAGUARD_DEMO_VIEWER_PASSWORD"),
}


def required(env: Mapping[str, str | None], name: str) -> str:
    """The value of a setting. A missing or placeholder value stops the script."""
    value = env.get(name)
    if not value or value.startswith("replace-me"):
        raise SystemExit(f"{name} is not set. Set it in .env or in the environment.")
    return value


def create_users(admin: Api, env: Mapping[str, str | None]) -> None:
    """Create the demo users that do not exist yet."""
    existing = {user["username"] for user in admin.get("/users")}
    for username, (role, variable) in DEMO_USERS.items():
        if username in existing:
            print(f"User {username} is already there")
            continue
        user = {"username": username, "password": required(env, variable), "role": role}
        admin.post("/users", json=user)
        print(f"User {username} ({role}) created; the password is in {variable}")


def create_dataset(analyst: Api) -> str:
    """Upload the example files, confirm their mapping and return the dataset id."""
    for dataset in analyst.get("/datasets"):
        if dataset["name"] == DATASET_NAME:
            print(f"Dataset '{DATASET_NAME}' is already there")
            return str(dataset["id"])
    files = [(name, (FIXTURES / name).read_bytes()) for name in FILES]
    dataset_id = str(analyst.upload("/datasets", DATASET_NAME, files)["id"])
    mapping = (FIXTURES / MAPPING_FILE).read_bytes()
    analyst.put(f"/datasets/{dataset_id}/mapping", json=json.loads(mapping))
    print(f"Dataset '{DATASET_NAME}' uploaded and its mapping confirmed")
    return dataset_id


def create_assessment(analyst: Api, dataset_id: str) -> None:
    """Assess the dataset once, and write the summary."""
    if any(run["dataset_id"] == dataset_id for run in analyst.get("/runs")):
        print("The assessment is already there")
        return
    run_id = analyst.post(f"/datasets/{dataset_id}/assess")["id"]
    run = analyst.post(f"/runs/{run_id}/explanation")
    print(f"Assessment finished: overall score {run['summary']['overall_score']:.1%}")


def seed(api_url: str, env: Mapping[str, str | None]) -> None:
    """Create everything that is missing."""
    admin_name = required(env, "DATAGUARD_ADMIN_USERNAME")
    admin = Api(api_url, log_in(api_url, admin_name, required(env, "DATAGUARD_ADMIN_PASSWORD")))
    create_users(admin, env)
    password = required(env, "DATAGUARD_DEMO_ANALYST_PASSWORD")
    analyst = Api(api_url, log_in(api_url, "demo_analyst", password))
    create_assessment(analyst, create_dataset(analyst))


def main() -> int:
    """Return 0 when the demo content is there."""
    names = ["DATAGUARD_API_URL", "DATAGUARD_ADMIN_USERNAME", "DATAGUARD_ADMIN_PASSWORD"]
    names += [variable for _, variable in DEMO_USERS.values()]
    stored = {**dotenv_values(".env"), **os.environ}
    env = {name: stored.get(name) for name in names}
    api_url = env["DATAGUARD_API_URL"] or "http://127.0.0.1:8000"
    try:
        seed(api_url, env)
    except ApiError as error:
        print(f"Failed: {error}")
        return 1
    print("Ready. Open the user interface and log in as demo_analyst.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

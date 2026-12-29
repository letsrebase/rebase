"""Starts the CI machine for queued jobs, deallocates it when idle, reruns what an eviction cost,
and registers its runners, so that the App's private key never reaches the machine.

Two blobs, `activity` and `started`, are timestamps either function writes and the last one
wins; `timer.json` is the timer's alone, which Azure runs one at a time.
"""

import json
import logging
import os
import secrets
import time
import urllib.error

import azure.functions as func
import jwt
import logic
from clients import Azure, GitHub, timestamp, verified_claims

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def settings() -> tuple[dict[str, set[str]], str, Azure]:
    repositories = {
        name.lower(): {label.lower() for label in labels}
        for name, labels in json.loads(os.environ["CI_REPOSITORIES"]).items()
    }
    azure = Azure(os.environ["CI_VM_ID"], os.environ["CI_STATE_URL"])
    return repositories, os.environ["CI_POOL_LABEL"].lower(), azure


def start(azure: Azure) -> None:
    azure.start()
    now = time.time()
    azure.write("started", now)
    azure.write("activity", now)
    logging.info("Starting the machine")


def app_client() -> GitHub:
    return GitHub(os.environ["GITHUB_APP_ID"], os.environ["GITHUB_APP_PRIVATE_KEY"])


@app.route(route="register", methods=["POST"])
def register(request: func.HttpRequest) -> func.HttpResponse:
    """The machine, proving itself with its identity's token, gets a one-job runner."""
    token = (request.headers.get("authorization") or "").removeprefix("Bearer ")
    tenant_id = os.environ["CI_TENANT_ID"]
    try:
        claims = verified_claims(token, tenant_id)
    except jwt.PyJWTError as error:
        logging.warning("Registration refused: %s", error)
        return func.HttpResponse("bad token", status_code=401)
    if not logic.is_machine_token(
        claims,
        now=time.time(),
        tenant_id=tenant_id,
        principal_id=os.environ["CI_VM_PRINCIPAL_ID"],
    ):
        logging.warning("Registration refused to %s", claims.get("oid"))
        return func.HttpResponse("not the machine", status_code=403)
    runners = json.loads(os.environ["CI_RUNNERS"])
    owner = request.get_json().get("owner")
    runner = logic.registration(
        owner, runners, os.environ["CI_POOL_LABEL"].lower(), secrets.token_hex(4)
    )
    if runner is None:
        return func.HttpResponse("unknown owner", status_code=403)
    scope, group = runners[owner]["scope"], runners[owner]["group"]
    github = app_client()
    if scope.startswith("repos/") and github.request(scope)["private"] is not True:
        logging.error("%s is public: no runner for it", scope)
        return func.HttpResponse("public repository", status_code=403)
    # Every repository and organisation has the Default group, id 1.
    runner["runner_group_id"] = 1
    if group:
        groups = github.request(scope, "/actions/runner-groups?per_page=100")["runner_groups"]
        runner["runner_group_id"] = next(g["id"] for g in groups if g["name"] == group)
    reply = github.request(scope, "/actions/runners/generate-jitconfig", "POST", runner)
    return func.HttpResponse(
        json.dumps({"encoded_jit_config": reply["encoded_jit_config"]}),
        mimetype="application/json",
    )


@app.route(route="webhook", methods=["POST"])
def webhook(request: func.HttpRequest) -> func.HttpResponse:
    body = request.get_body()
    if not logic.verify_signature(
        os.environ.get("GITHUB_WEBHOOK_SECRET"), body, request.headers.get("x-hub-signature-256")
    ):
        return func.HttpResponse("bad signature", status_code=401)
    repositories, pool_label, azure = settings()
    action = logic.webhook_action(
        request.headers.get("x-github-event"), json.loads(body), repositories, pool_label
    )
    if action is None:
        return func.HttpResponse("ignored")
    if action == "start" and azure.vm()[0] in logic.STARTABLE:
        start(azure)
    else:
        azure.write("activity", time.time())
    return func.HttpResponse("ok", status_code=202)


def pool_jobs(
    github: GitHub, repositories: dict[str, set[str]], pool_label: str
) -> list[logic.Job]:
    """Queued and running jobs of the pool in the allowed repositories that are private."""
    jobs = []
    for repository in repositories:
        scope = f"repos/{repository}"
        try:
            if github.request(scope)["private"] is not True:
                logging.warning("%s is public: ignored", repository)
                continue
        except urllib.error.HTTPError as error:
            # Gone, or the App is not installed there: it must not keep the machine up for ever.
            if error.code != 404:
                raise
            logging.warning("%s is not readable by the App", repository)
            continue
        runs = {
            run["id"]
            for status in ("queued", "in_progress")
            for run in github.request(scope, f"/actions/runs?status={status}&per_page=100")[
                "workflow_runs"
            ]
        }
        for run_id in runs:
            path = f"/actions/runs/{run_id}/jobs?filter=latest&per_page=100"
            jobs += [
                logic.Job(
                    id=job["id"],
                    run_id=run_id,
                    repository=repository,
                    status=job["status"],
                    runner_name=job.get("runner_name") or "",
                    started_at=timestamp(job.get("started_at")),
                )
                for job in github.request(scope, path)["jobs"]
                if logic.on_pool(
                    job["labels"],
                    job.get("runner_name") or "",
                    repository,
                    repositories,
                    pool_label,
                )
            ]
    return jobs


def rerun_evicted(github: GitHub, evicted: dict[str, list]) -> bool:
    """Reruns the finished runs that lost jobs, forgets the settled ones. True if it reran."""
    runs: dict[tuple[str, int], set[int]] = {}
    for job_id, (repository, run_id) in evicted.items():
        runs.setdefault((repository, run_id), set()).add(int(job_id))
    reran = False
    for (repository, run_id), lost in runs.items():
        scope = f"repos/{repository}"
        try:
            run = github.request(scope, f"/actions/runs/{run_id}")
            jobs = github.request(scope, f"/actions/runs/{run_id}/jobs?filter=latest&per_page=100")[
                "jobs"
            ]
            decision = logic.rerun_decision(
                run_status=run["status"],
                run_conclusion=run["conclusion"],
                run_attempt=run["run_attempt"],
                conclusions={job["id"]: job["conclusion"] for job in jobs},
                evicted=lost,
            )
            if decision == "wait":
                continue
            if decision == "rerun":
                github.request(scope, f"/actions/runs/{run_id}/rerun-failed-jobs", "POST")
                reran = True
                logging.warning("Reran the jobs %s run %s lost to an eviction", repository, run_id)
        except urllib.error.HTTPError as error:
            logging.error("Run %s of %s: %s", run_id, repository, error)
            if error.code >= 500:
                continue
        for job_id in lost:
            del evicted[str(job_id)]
    return reran


@app.timer_trigger(schedule="0 */5 * * * *", arg_name="timer")
def tick(timer: func.TimerRequest) -> None:
    repositories, pool_label, azure = settings()
    github = app_client()
    power, created_at = azure.vm()
    state = azure.read("timer.json") or {"power": None, "evicted": {}}
    plan = logic.plan_tick(
        now=time.time(),
        power=power,
        previous_power=state["power"],
        created_at=created_at,
        started_at=azure.read("started") or 0.0,
        last_active=azure.read("activity"),
        jobs=pool_jobs(github, repositories, pool_label),
        pool_label=pool_label,
    )
    azure.write("activity", plan.last_active)
    state["power"] = power
    for job in plan.evicted:
        state["evicted"][str(job.id)] = [job.repository, job.run_id]
    # Saved before anything that can fail: an eviction seen once must not be forgotten.
    azure.write("timer.json", state)
    reran = rerun_evicted(github, state["evicted"])
    azure.write("timer.json", state)
    if plan.start:
        start(azure)
    elif plan.deallocate and not reran:
        azure.deallocate()
        logging.info("Idle: deallocating the machine")

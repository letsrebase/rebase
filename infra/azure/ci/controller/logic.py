"""What the controller decides. No I/O here, so the tests call it with plain values."""

import hashlib
import hmac
from collections.abc import Collection, Mapping
from dataclasses import dataclass

IDLE_SECONDS = 600
MAX_RERUNS = 2
STARTABLE = frozenset({"deallocated", "stopped"})
# `stopped` is a shutdown from inside, which any job can do: the job is lost all the same, and
# Azure goes on billing the machine until it is deallocated.
EVICTED = frozenset({"deallocating", "deallocated", "stopped"})
# The machine asks for a token of this audience; its identity holds no role on Azure's API.
TOKEN_AUDIENCE = "https://management.azure.com/"


@dataclass(frozen=True)
class Job:
    id: int
    run_id: int
    repository: str
    status: str
    runner_name: str
    started_at: float


@dataclass(frozen=True)
class Plan:
    start: bool
    deallocate: bool
    last_active: float
    evicted: list[Job]


def verify_signature(secret: str | None, body: bytes, header: str | None) -> bool:
    # An unresolved Key Vault reference is the literal "@Microsoft.KeyVault(...)", which anyone
    # can guess: it must never work as the key.
    if not secret or secret.startswith("@Microsoft.KeyVault") or not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def is_machine_token(claims: Mapping, *, now: float, tenant_id: str, principal_id: str) -> bool:
    """Claims of a token whose signature is already verified: is it the machine's own identity?"""
    return (
        claims.get("aud") == TOKEN_AUDIENCE
        and claims.get("iss") == f"https://sts.windows.net/{tenant_id}/"
        and claims.get("exp", 0) > now
        and claims.get("oid") == principal_id
    )


def registration(
    owner: object, runners: Mapping[str, Mapping], pool_label: str, suffix: str
) -> dict | None:
    """Body of GitHub's generate-jitconfig for one runner of `owner`, None if not allowed."""
    if not isinstance(owner, str) or owner not in runners:
        return None
    return {
        "name": f"{pool_label}-{owner}-{suffix}",
        "labels": list(runners[owner]["labels"]),
        "work_folder": "_work",
    }


def is_pool_job(
    labels: Collection[str],
    repository: str,
    private: object,
    repositories: Mapping[str, Collection[str]],
    pool_label: str,
) -> bool:
    """`repositories` maps lowercase owner/repo to the lowercase labels of its runners."""
    runner = repositories.get(repository.lower())
    wanted = {label.lower() for label in labels}
    return (
        private is True and runner is not None and pool_label in wanted and wanted.issubset(runner)
    )


def webhook_action(
    event: str | None,
    payload: Mapping,
    repositories: Mapping[str, Collection[str]],
    pool_label: str,
) -> str | None:
    """`start` for a queued job of the pool, `busy` for its later events, None otherwise."""
    if event != "workflow_job":
        return None
    job = payload.get("workflow_job") or {}
    repository = payload.get("repository") or {}
    if not is_pool_job(
        job.get("labels") or [],
        repository.get("full_name") or "",
        repository.get("private"),
        repositories,
        pool_label,
    ):
        return None
    return {"queued": "start", "in_progress": "busy", "completed": "busy"}.get(
        payload.get("action")
    )


def on_pool(
    labels: Collection[str],
    runner_name: str,
    repository: str,
    repositories: Mapping[str, Collection[str]],
    pool_label: str,
) -> bool:
    """Whether a job of a private repository asks for the pool, or already runs on the machine.

    The runners also answer to the plain `self-hosted` labels, so a job can be on the machine
    without having named the pool: deallocating then would kill it."""
    return runner_name.startswith(f"{pool_label}-") or is_pool_job(
        labels, repository, True, repositories, pool_label
    )


def plan_tick(
    *,
    now: float,
    power: str,
    previous_power: str | None,
    created_at: float,
    started_at: float,
    last_active: float | None,
    jobs: Collection[Job],
    pool_label: str,
) -> Plan:
    # A job still in progress on one of our runners while the machine is down, or since before
    # its last start, lost its runner to an eviction: the machine is never deallocated here
    # with a job in progress, and a shutdown kills the runner before it can report anything.
    evicted = [
        job
        for job in jobs
        if job.status == "in_progress"
        and job.runner_name.startswith(f"{pool_label}-")
        and (power in EVICTED or job.started_at < started_at)
    ]
    lost = {job.id for job in evicted}
    queued = any(job.status == "queued" for job in jobs)
    busy = queued or any(job.status == "in_progress" and job.id not in lost for job in jobs)
    # A machine that has just come up, however it did, gets the full idle time.
    came_up = power == "running" and previous_power != "running"
    if busy or came_up or last_active is None:
        last_active = now
    last_active = max(last_active, created_at)
    return Plan(
        start=queued and power in STARTABLE,
        deallocate=not busy
        and (power == "stopped" or (power == "running" and now - last_active >= IDLE_SECONDS)),
        last_active=last_active,
        evicted=evicted,
    )


def rerun_decision(
    *,
    run_status: str,
    run_conclusion: str | None,
    run_attempt: int,
    conclusions: Mapping[int, str | None],
    evicted: Collection[int],
) -> str:
    """`wait`, `rerun` or `drop` for a run that lost jobs to an eviction.

    `conclusions` maps every job of the latest attempt to its conclusion. Rerunning the failed
    jobs reruns all of them, so one that failed on a live machine rules the whole run out.
    """
    if run_status != "completed":
        return "wait"
    failed = {
        job for job, conclusion in conclusions.items() if conclusion in ("failure", "timed_out")
    }
    if (
        run_conclusion == "cancelled"
        or run_attempt > MAX_RERUNS
        or not failed
        or not failed.issubset(evicted)
    ):
        return "drop"
    return "rerun"

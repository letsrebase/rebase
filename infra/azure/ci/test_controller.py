"""The controller's decisions (controller/logic.py): `python3 -m unittest` from this directory."""

import hashlib
import hmac
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "controller"))

import logic  # noqa: E402

POOL = "rebase-ci"
REPOSITORIES = {"acme/widgets": {"self-hosted", "linux", "x64", POOL}}
NOW = 100_000.0


def event(action="queued", labels=("self-hosted", POOL), repository="Acme/Widgets", private=True):
    return {
        "action": action,
        "workflow_job": {"labels": list(labels)},
        "repository": {"full_name": repository, "private": private},
    }


def job(status="in_progress", job_id=1, runner=f"{POOL}-acme-1-abc", started_at=NOW - 60):
    runner_name = "" if status == "queued" else runner
    return logic.Job(job_id, 7, "acme/widgets", status, runner_name, started_at)


def plan(
    jobs=(), power="running", previous="running", last_active=NOW, started_at=0.0, created_at=0.0
):
    return logic.plan_tick(
        now=NOW,
        power=power,
        previous_power=previous,
        created_at=created_at,
        started_at=started_at,
        last_active=last_active,
        jobs=list(jobs),
        pool_label=POOL,
    )


def rerun(conclusions, evicted, attempt=1, status="completed", conclusion="failure"):
    return logic.rerun_decision(
        run_status=status,
        run_conclusion=conclusion,
        run_attempt=attempt,
        conclusions=conclusions,
        evicted=evicted,
    )


class Signature(unittest.TestCase):
    BODY = b'{"action": "queued"}'
    GOOD = "sha256=" + hmac.new(b"secret", BODY, hashlib.sha256).hexdigest()

    def test_genuine(self):
        self.assertTrue(logic.verify_signature("secret", self.BODY, self.GOOD))

    def test_forged(self):
        self.assertFalse(logic.verify_signature("other", self.BODY, self.GOOD))
        self.assertFalse(logic.verify_signature("secret", self.BODY + b" ", self.GOOD))
        self.assertFalse(logic.verify_signature("secret", self.BODY, "sha256=\u00e9"))

    def test_missing(self):
        for header in (None, "", self.GOOD.removeprefix("sha256=")):
            self.assertFalse(logic.verify_signature("secret", self.BODY, header))

    def test_unconfigured_secret_signs_nothing(self):
        reference = "@Microsoft.KeyVault(VaultName=v;SecretName=s)"
        forged = "sha256=" + hmac.new(reference.encode(), self.BODY, hashlib.sha256).hexdigest()
        self.assertFalse(logic.verify_signature(reference, self.BODY, forged))
        empty = "sha256=" + hmac.new(b"", self.BODY, hashlib.sha256).hexdigest()
        self.assertFalse(logic.verify_signature("", self.BODY, empty))


class Registration(unittest.TestCase):
    TENANT = "tenant"
    CLAIMS = {
        "aud": logic.TOKEN_AUDIENCE,
        "iss": "https://sts.windows.net/tenant/",
        "oid": "machine",
        "exp": NOW + 60,
    }
    RUNNERS = {"acme": {"labels": ["self-hosted", "linux", "x64", POOL]}}

    def machine(self, **changed):
        return logic.is_machine_token(
            self.CLAIMS | changed, now=NOW, tenant_id=self.TENANT, principal_id="machine"
        )

    def test_the_machine(self):
        self.assertTrue(self.machine())

    def test_token_of_another_identity(self):
        self.assertFalse(self.machine(oid="somebody-else"))
        self.assertFalse(self.machine(oid=None))
        self.assertFalse(self.machine(iss="https://sts.windows.net/other-tenant/"))

    def test_wrong_audience(self):
        self.assertFalse(self.machine(aud="https://vault.azure.net"))

    def test_expired(self):
        self.assertFalse(self.machine(exp=NOW))

    def test_owner_not_allowed(self):
        for owner in ("elsewhere", None, ["acme"]):
            self.assertIsNone(logic.registration(owner, self.RUNNERS, POOL, "1"), owner)

    def test_one_runner_of_an_allowed_owner(self):
        runner = logic.registration("acme", self.RUNNERS, POOL, "1a2b")
        # The prefix is how an eviction recognises the pool's runners.
        self.assertEqual(runner["name"], f"{POOL}-acme-1a2b")
        self.assertEqual(runner["labels"], ["self-hosted", "linux", "x64", POOL])


class Webhook(unittest.TestCase):
    def action(self, payload, name="workflow_job"):
        return logic.webhook_action(name, payload, REPOSITORIES, POOL)

    def test_queued_pool_job_starts(self):
        self.assertEqual(self.action(event()), "start")
        self.assertEqual(self.action(event("completed")), "busy")
        self.assertIsNone(self.action(event("waiting")))
        self.assertIsNone(self.action(event(), name="push"))

    def test_wrong_label(self):
        # Without the pool's label it belongs to another pool; with one nobody carries it
        # would wait for ever on a running machine.
        self.assertIsNone(self.action(event(labels=("self-hosted", "linux", "x64"))))
        self.assertIsNone(self.action(event(labels=("self-hosted", POOL, "gpu"))))

    def test_public_or_unlisted_repository(self):
        self.assertIsNone(self.action(event(private=False)))
        self.assertIsNone(self.action(event(private=None)))
        self.assertIsNone(self.action(event(repository="acme/other")))


class Tick(unittest.TestCase):
    def test_idle_for_ten_minutes(self):
        self.assertFalse(plan(last_active=NOW - 599).deallocate)
        self.assertTrue(plan(last_active=NOW - 600).deallocate)

    def test_work_keeps_the_machine(self):
        for status in ("queued", "in_progress"):
            result = plan([job(status)], last_active=NOW - 3600)
            self.assertFalse(result.deallocate, status)
            self.assertEqual(result.last_active, NOW)

    def test_fresh_machine_gets_the_idle_time(self):
        # Started by hand, seen for the first time, or just replaced by Terraform.
        self.assertFalse(plan(previous="deallocated", last_active=NOW - 3600).deallocate)
        self.assertFalse(plan(previous=None, last_active=None).deallocate)
        self.assertFalse(plan(last_active=NOW - 3600, created_at=NOW - 60).deallocate)

    def test_queued_job_starts_a_machine_that_is_down(self):
        for power in ("deallocated", "stopped"):
            self.assertTrue(plan([job("queued")], power=power).start, power)

    def test_machine_already_starting_or_running(self):
        for power in ("starting", "running", "deallocating"):
            self.assertFalse(plan([job("queued")], power=power).start, power)

    def test_running_job_on_a_machine_that_is_down_was_evicted(self):
        result = plan([job()], power="deallocated")
        self.assertEqual([j.id for j in result.evicted], [1])
        self.assertFalse(result.start)

    def test_eviction_seen_after_the_machine_was_started_again(self):
        result = plan([job(started_at=NOW - 300)], started_at=NOW - 100, last_active=NOW - 3600)
        self.assertEqual([j.id for j in result.evicted], [1])
        self.assertTrue(result.deallocate, "a lost job must not count as work")

    def test_running_job_on_a_live_machine_is_not_evicted(self):
        self.assertEqual(plan([job(started_at=NOW - 60)], started_at=NOW - 100).evicted, [])

    def test_another_pools_runner_is_not_ours(self):
        self.assertEqual(plan([job(runner="ci-runner-1")], power="deallocated").evicted, [])

    def test_shut_down_from_inside_is_deallocated_and_its_job_lost(self):
        decision = plan(jobs=[job()], power="stopped")
        self.assertTrue(decision.deallocate)
        self.assertEqual([lost.id for lost in decision.evicted], [1])

    def test_queued_job_restarts_a_machine_shut_down_from_inside(self):
        decision = plan(jobs=[job(status="queued", runner="")], power="stopped")
        self.assertTrue(decision.start)
        self.assertFalse(decision.deallocate)

    def test_job_that_landed_on_the_machine_without_naming_the_pool(self):
        plain = ("self-hosted", "linux", "x64")
        listed = {"Acme/Widgets": {POOL}}
        self.assertTrue(logic.on_pool(plain, f"{POOL}-acme-1-abc", "Acme/Widgets", listed, POOL))
        self.assertFalse(logic.on_pool(plain, "vps-1", "Acme/Widgets", listed, POOL))


class Rerun(unittest.TestCase):
    def test_evicted_jobs_are_rerun(self):
        self.assertEqual(rerun({1: "failure", 2: "success", 3: "cancelled"}, {1}), "rerun")

    def test_waits_for_the_run_to_end(self):
        self.assertEqual(rerun({1: None}, {1}, status="in_progress", conclusion=None), "wait")

    def test_real_failure_is_never_rerun(self):
        self.assertEqual(rerun({1: "failure"}, set()), "drop")
        # Rerunning the failed jobs would rerun job 2 with it.
        self.assertEqual(rerun({1: "failure", 2: "failure"}, {1}), "drop")

    def test_eviction_that_cost_nothing(self):
        self.assertEqual(rerun({1: "success"}, {1}, conclusion="success"), "drop")
        self.assertEqual(rerun({1: "cancelled"}, {1}, conclusion="cancelled"), "drop")

    def test_two_reruns_at_most(self):
        self.assertEqual(rerun({1: "failure"}, {1}, attempt=2), "rerun")
        self.assertEqual(rerun({1: "failure"}, {1}, attempt=3), "drop")


if __name__ == "__main__":
    unittest.main()

# AGENTS.md: working in the rebase monorepo

Orientation for agents and for humans. Read this before touching anything at the
root. Facts that are true of one project only live in that project's own
`projects/<name>/AGENTS.md`, which is the file you should also read when you work
there; both Claude Code and omp load the nearest one.

## What this repository is

One repository for every rebase project. PigroCRM is the first of them and, today,
the only one; it is a project in here, not the point of the place. Projects are
allowed to use different stacks, and are expected to share as much of their
dependency graph and their tooling as they honestly can.

```
projects/<name>/     everything one project owns: its apps, its packages, its docs,
                     its Dockerfiles, its compose file, its deploy scripts
shared/<name>/       code or assets used by more than one project
tooling/<name>/      configuration shared by every project
docs/                documentation about the monorepo itself, never about a project
```

`shared/brand` is the first of those and shows what belongs there: the palette, the
typeface, the brand mark and the contrast maths every surface measures its colour pairs
with, which the CRM and the website must agree on and neither can own.
`shared/analytics` is the second: the one PostHog project every surface reports to, and
the policy the SPAs initialise it with. `shared/ui` is the third and the largest: the
token layer both SPAs render on and the seventeen primitives they share, with a gallery
that renders every one of them and the contract tests that hold them to the record. **A
primitive is generated there and nowhere else**: the repository has exactly one
`components.json`, in that package, so `shadcn add` cannot quietly grow another local
copy inside an application (REB-304). A project small enough to be a
single artifact may be one package at its own root rather than growing an `apps/`
directory with one entry in it, which is what
`projects/website` is. `tooling/` holds the client-repo starter kit, the weekly
Snyk report, the workflow kit, the English lint and the Google Docs template, and a
directory is not created there before something real goes in it.

## The dependency rule, which is the whole reason these projects live together

**One `uv.lock` and one `pnpm-lock.yaml`, both at the root.** Two projects resolving
SQLAlchemy or TypeScript twice, at two versions, is the thing a monorepo exists to
make impossible.

- **Python**: `pyproject.toml` at the root is the uv workspace. Its `members` list
  names every package one by one rather than globbing, because `projects/*/apps/*`
  also matches `apps/web` (a Vite app with no `pyproject.toml`) and uv refuses to
  start on a member without one.
- **Node**: `pnpm-workspace.yaml` globs, because pnpm ignores a directory with no
  `package.json`. Its `catalog:` block is the single source of truth for
  build-and-test toolchain versions. A package writes `"typescript": "catalog:"`.
  **What a project ships to its users stays in that project's own `package.json`**;
  what it needs in order to be built, linted and tested belongs in the catalog.

One resolution means one version of a library for everybody. That is the point, and
it has a cost: a project that genuinely needs an incompatible pin has to leave the
workspace and carry its own lock. That is an exception with a reason written down,
never a default.

## Commands

Everything runs from the repository root.

```
uv sync --frozen                       # one virtualenv for every Python package
uv run ruff check projects/pigrocrm    # lint one project
uv run mypy                            # every Python source root (see [tool.mypy] files)
uv run pytest -q projects/pigrocrm/packages/core/tests   # narrow to what you touched

pnpm install --frozen-lockfile
pnpm --filter web lint
pnpm --filter web test
```

`pytest`'s `testpaths` and `mypy`'s `files` are at the root and name each project's
paths in full. Both resolve relative to the working directory rather than to the file
they are written in, which is why there is no per-project config file to `cd` into:
that only works when you happen to be in the right place, and silently checks
nothing when you are not. Narrow to one project by passing its paths as arguments.

`ruff` is the exception, because it really does resolve per file: the root
`ruff.toml` is the monorepo-wide style and each project extends it.

## Verification: three tiers, and where each check lives

1. **Local, before the PR exists**: `.github/preflight.json`, run by the workflow kit's
   `python3 .github/kit/bin/preflight` (no install, Python 3.10 and git). Everything
   expensive: the full Python suite, Playwright, the images. `--list` prints what your
   diff selects before you trust it; `--install-hook` runs it on push.
2. **`pull_request`**: one cheap gate per project, scoped by `dorny/paths-filter`, plus
   the workflow kit's own job (`kit · check and PR lint`): the PR's title and body
   against `.github/workflow.json`, and the kit's copy against its manifest; and the
   English lint (`english · identifiers and comments`, seconds), which reads every
   project's names and comments and fails on Italian in them (§ Conventions).
3. **`push` to `main`**: the heavy tier (the images), scoped by the
   same filters. It was unconditional until 2026-09-09, when the measurement said
   1,564 hosted minutes in eight days against a 2,000/month allowance on a private
   repository. The repository went public 2026-09-10 and hosted minutes are free now,
   but the scoping stays: a fifteen-minute trunk run on a docs commit is still a cost,
   just in waiting rather than in money (`docs/design/DECISIONS.md`, 2026-09-10). A
   push that cannot reach a project does not pay for that project's suite. When a push
   has no reachable base commit the filters are skipped and everything runs. A
   release tag (`<project>-v<semver>`, which `ci.yml` also listens to) runs every job
   of the project its prefix names and of the shared packages that project uses, and
   nothing else (REB-563): a production deploy is gated on the run of the tag itself,
   since the trunk's run for the same commit may have skipped every job of that
   project and still concluded green, and the tag's run never skips it. A nightly
   `schedule` run on `main` (`17 3 * * *` UTC) earns the full run for a different
   reason, buying back "the trunk proves the whole tree" without
   putting it on the critical path of a merge; it costs no separate mechanism, since a
   `schedule` event carries no `before` either and falls into the same fallback. The
   `changes` job also publishes its verdict as the `changed-paths` artifact, which is
   what each deploy reads instead of recomputing the same paths for itself; the
   schedule run skips publishing it, since `deploy-*.yml`'s `workflow_run` guard
   already requires `github.event.workflow_run.event == 'push'` and a scheduled run's
   event never satisfies it, so nothing reads for a nightly run anyway.

**A check that stops running on a PR must appear in `preflight.json`.** Verification
did not get cheaper, it moved; a heavy check in neither tier is a hole.

**Two things about the Python suite, measured on 2026-09-09 and 2026-09-28 and
easy to undo by accident.** It runs
under `-n auto --dist loadfile`, which works because each xdist worker starts its own
PostgreSQL from the session-scoped fixture in the repository's root `conftest.py`, one
per worker for every test root of every project, each root cloning its schema from a
template built once (REB-579: a new test root clones, it never starts a container, and
a migration test asks that fixture for an empty database); `loadfile` is what keeps a
file's tests on one worker, as the module-scoped fixtures require. A test that only passes in
alphabetical order fails here, which is the point: four did, and they were fixed
rather than pinned. And on CI the suite is four jobs, not one: `ci.yml` calls the
gate in a four-way matrix and each job runs every fourth file of the sorted list
(`_python-gate.yml`'s `shard` input), because one job was 355s of a run whose next
longest job was 174s (REB-561). The `slow` and `planner` markers are deselected on
every tier and no test carries them since REB-580: the fifty-thousand-row planner corpus
went, because a space's tables never reach the size where the plan it asserted matters.

**A killed run's PostgreSQL is removed by the next session, and on a local Docker daemon
none listens publicly.** There the fixture publishes it on `127.0.0.1` (a port published on
every interface is accepted by Docker's own iptables rules ahead of UFW); a remote daemon
keeps Docker's default binding, so its exposure is that host's firewall's. It labels the
container `letsrebase.tests.owner` with the pytest process that started it, so the next
session removes any whose owner is gone: that is what cleans up after a killed run when
`TESTCONTAINERS_RYUK_DISABLED=true` is set (REB-854). CI sets it in `_python-gate.yml`
(REB-860): Ryuk, the one container published on every interface, failed to start there
with «address already in use» five times in two days, and a runner is discarded after
the job anyway. Never remove a labelled container by hand while its owner is alive.

`ci` is the aggregate job and the only status check this repository should ever be
asked to require, and since 2026-09-10 it is required: the ruleset "main: pull
request and green ci" refuses a direct push to `main`, a force-push and a branch
deletion, and asks for a pull request whose `ci` context is green (no approval count,
since two people merge their own work here). A second ruleset makes tags immutable,
so a release tag can be created and never moved or deleted. Every other job name can
change forever without a ruleset edit.
Two traps that fail silently, both already handled in `ci.yml` and both worth
knowing before you edit it:

- A job that `needs` a skipped or failed job is skipped too, **whatever its own `if`
  says**, unless that `if` contains a status-check function. `changes` runs on every
  event now, but the day it fails, `!cancelled() &&` is what keeps the suite running
  instead of skipping it wholesale while `ci` reports **green**.
- Never put a `paths` filter on `on:`. A workflow that does not run reports no
  contexts, and the PR becomes unmergeable rather than passing.

Adding a project means adding one filter to `changes` and one or two jobs that call
`_python-gate.yml` / `_node-gate.yml`. It must not mean another CI workflow file.

**Deploy is a fourth thing, and it is not a status check.** Two environments per
project: preview when CI concludes green on `main` for a commit that touched the
project, production only on a project-scoped tag, `<project>-v<semver>`. **Never by
hand**: no `docker compose up`, `rsync` or `git pull` on the server is a release, for
any stack in any environment (`docs/design/DECISIONS.md`, 2026-09-09); a deploy that is
not armed gets armed. The mechanism is shared (`_deploy-compose.yml`); the trigger is
per project (`deploy-<project>.yml`), so two projects can never deploy each other by
accident.
Per-environment configuration is a **GitHub Environment**, holding the same five
secrets everywhere: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_PATH`, `DEPLOY_SSH_KEY` and
`DEPLOY_KNOWN_HOSTS`, the host's own public key, pinned: the deploy verifies the host
against it with `StrictHostKeyChecking=yes` and never runs `ssh-keyscan` (REB-653). The
caller must pass `secrets: inherit`, or a reusable workflow reads all five as empty
strings. Both environments stay off until their arming variable exists. The runbook,
and how the pinned key is captured and confirmed on the host, is
`docs/adding-a-project.md` §7.

**Where all of that lands: two servers, and only two** (`docs/architecture.md` § Where it
runs). The Hetzner origin hosts the website, the hub, PigroCRM and Documenso (Vaultwarden
is to follow) behind one nginx, the first three with production and preview side by side,
and every `DEPLOY_HOST` is that machine. A separate server runs the self-hosted runner pool for
CI/CD (`docs/ci-runner-pool.md`); today it serves the private client repositories, while
this repository's own workflows run on GitHub-hosted runners and reach the origin over
SSH. "The server" and "the host" in this repository's docs mean the origin.

**The preview triggers on `workflow_run`, and that is a cost decision with two
consequences worth knowing.** It used to trigger on the push and then poll the API
until CI finished, on a billed runner: measured on 2026-09-09, 458 of 514 billed
seconds were that sleep and 51 were the deploy. Since the trigger is now CI's own
completion, first: `github.sha` on that event is the branch tip when the event fired,
not the commit that was verified, so the caller passes
`github.event.workflow_run.head_sha` as the `ref` input and `_deploy-compose.yml`
checks out, verifies and records that. Second: a `workflow_run` workflow only ever
runs in the version on the default branch, so a change to a deploy file cannot be
tested on a branch and is proven on the trunk instead.

**The weekly Snyk scan is a fifth thing, and not a status check either.** Every Monday
at 06:00 UTC, after Dependabot, `.github/workflows/snyk-weekly.yml` runs `snyk test` on
the pnpm workspace and on the Python dependencies exported from `uv.lock`, `snyk code
test`, and `snyk container test` on the five images built as tier 3 builds them, and
files what it finds (§ Conventions). It never runs `snyk monitor`. It needs two
repository secrets, `SNYK_TOKEN` and `LINEAR_API_KEY`; how to set and rotate them, and
the dry run (`gh workflow run snyk-weekly.yml -f dry_run=true`), are in
`tooling/snyk-weekly/README.md`.

**The daily Linear audit is a sixth thing, read-only and not a status check.** Every
morning at 06:20 UTC `.github/workflows/linear-audit.yml` runs the workflow kit's
`linear_audit.py` against team `rebase` with the same `LINEAR_API_KEY`: cards without a
project, a milestone, a priority, one type and one area label, a title under 80
characters or (filed in the last day) a `**Done when.**` line, and projects owing an
update or the Completed state. It prints identifiers and project names only, since the
run log is public; a red run is the list to fix. Before any of that, in Claude Code and
omp, the kit's Linear gate refuses a card, comment or update that breaks the
`linear-content` rules a machine can check (`.claude/settings.json`,
`.omp/hooks/pre/linear-gate.ts`).

## Conventions

- **Conventional Commits**, in English, in the first person, written the way a person
  writes. No em dashes, no "not just X but Y", no emoji. The same goes for PR
  descriptions and issue bodies.
- **Never add an AI co-author trailer** to a commit or a PR, in any form.
- **No absolute paths** in committed code or tests. Derive them.
- **Everything in this repository is written in English.** Documentation, READMEs,
  code, comments, docstrings, test names, commit messages, pull requests, and
  everything written into Linear: issue titles, descriptions, comments and project
  updates. No exceptions for "just this one file": a repository half in one
  language is one nobody can hand to a contributor, and this one is meant to be
  open-sourceable.

  The line, and it is the only one: **what the product says to its users stays in the
  user's language**, which for PigroCRM is Italian. That means the strings a person
  reads or hears inside the product, not the code around them: UI copy, validation and
  error messages the web apps show, emails, push and Slack text, document templates and
  seeded content. **What the code publishes to a developer or an agent is English**
  (decided 2026-11-03, REB-908): the OpenAPI document (titles, summaries, route,
  schema and field descriptions), the MCP server's instructions, every tool, prompt and
  resource description and every parameter description, the prompt bodies, the hints
  only the MCP layer writes, and the CLI's help and output. Italian stays there only for
  proper nouns and Italian terms with no English equivalent (FatturaPA, SdI, INPS, PEC),
  and for a UI label quoted as the user sees it («Genera»).

  **Identifiers are English too** (decided 2026-11-02, REB-897 to REB-904): database
  tables, columns, enum values, constraint, index and policy names, REST paths, JSON
  fields and query parameters, MCP tool and parameter names, CLI flags, environment
  variables, module and file names, test names and comments. `docs/glossary.md` is the
  one mapping from an Italian term to its English name; add the term there before you
  invent a second one. `tooling/english-lint` enforces it on every pull request and in
  preflight: it fails on an Italian word in an identifier or a file name, on a comment
  or docstring written in Italian (a route's or a tool's included), and on the published
  keyword strings (`description=`, `summary=`, `title=`, `help=`, `instructions=` of
  FastAPI, Pydantic, MCP and argparse calls); it reads no other string literal, which
  is where the product's Italian lives. Run it with
  `python3 tooling/english-lint/english_lint.py <paths>` (`--summary` for counts per
  directory); its few exceptions, each with a reason, are in
  `tooling/english-lint/allowlist.py`.

  What stays as it is, deliberately, and is not retranslated: the dated design records
  under `projects/pigrocrm/docs/superpowers/` and the rows of `docs/design/DECISIONS.md`
  (rewriting a record is how a record stops being one), every Alembic revision up to
  the rename's own, the template variables people type (`{{cliente.provincia}}`), the
  keys of users' custom fields, the FatturaPA element names, and the few names that live
  outside our systems: the browser routes in bookmarks and sent mails (the redirect
  stubs, `/app/entra`'s 301), the API URLs of mails already sent (the hub's
  unsubscribe, team answer and magic link), the referral parameter `?rif=` next to its
  English name, and the indexed `/termini`. A new one of those is a decision, not a
  shortcut. Anything written from now on, there included, is English.
- A design decision that is a rule rather than a picture goes in
  `docs/design/DECISIONS.md`, as a row, with the date.
- **The tracker is Linear, and using it is not optional.** Team `rebase`, issue
  prefix `REB-`. Work that is not on the board did not happen, for either of us or
  for any agent either of us runs, and there is no second tracker for development: no
  GitHub Project other than the public roadmap below is part of this repo's flow.
- **A person opens one kind of GitHub issue here, and it is not development work.** An
  issue labelled `roadmap` is a point of the public roadmap
  (`github.com/orgs/letsrebase/projects/1`): the company, the contracts, the events,
  the merch, a product line named from far away. It is written in English like
  everything else, it carries the project's own `Area`, `Start`, `End` and `Status`
  fields (`Area` there is the roadmap's, not the board's `area:*` group), and it
  closes when that piece of work is done, which is how a reader sees what is
  finished. The label alone does not put it on the board: a new point is added by
  hand (`gh project item-add 1 --owner letsrebase --url <issue url>`) and its fields
  set there; closing the issue is what moves `Status` to `Done`. Nobody opens any other
  GitHub issue here (the weekly Snyk issue below is a workflow's), and the test is the
  shape of the work, not its subject: a point
  spans weeks or months, is owned by a founder and has no worktree of its own,
  which is why a product point (`#297`, `#302`) is still a roadmap point while every
  card under it is not. Anything one agent run can finish, a defect and a release
  step included, is a Linear card; in doubt, it is a Linear card, and only a founder
  opens a roadmap issue. A pull request may name the roadmap point it moves
  (`Roadmap: #297`) on the line right before its own `Linear: REB-N.` line, which
  stays last so `pr_lint.py`, a step of `ci`, still passes. `Closes #297` goes on
  that line only when merging that pull request really finishes the whole roadmap
  point, which on a milestone's draft PR means waiting for the card that finishes it.
- **The weekly Snyk issue is the other kind, and only its workflow opens it.** When the
  Monday scan finds anything at medium or above, `snyk-weekly.yml` files a GitHub issue
  labelled `security`, the way Dependabot files an alert, and its twin Linear card,
  labelled `security`, `parallel` and `area:ci` and left unassigned so whoever is free
  takes it. The work is done from the card like any other; the issue is closed with it.
  While either is open, the next Monday comments there instead of filing again
  (`docs/design/DECISIONS.md`, 2026-09-26).
- **A Dependabot pull request is the one PR without a card.** Version updates arrive
  on Monday mornings as `.github/dependabot.yml` schedules them, a security update the
  day its advisory lands; both are bumps and nothing else, titled `chore(deps): ...`,
  `chore(deps-dev): ...` or `ci(deps): ...`. One merges on green `ci` and a merge
  commit, and on nothing else: neither Greptile nor CodeRabbit reads a Dependabot PR
  by itself, by configuration (`excludeAuthors` in `.greptile/config.json`,
  `ignore_usernames` in `.coderabbit.yaml`), and nobody asks either for one with
  `@greptileai` or `@coderabbitai review`, which both would still answer. A bump changes pins and locks; the locks CodeRabbit leaves
  out of a review by default, an image it touches is proven by the trunk and not by a
  review, and CodeRabbit refuses the request on a bot PR with no seat of its own
  anyway (#514, 2026-10-05): the review would be of nothing
  (`docs/design/DECISIONS.md`, 2026-10-05, REB-639). Two things are invisible to that
  gate. The images are built on the
  trunk, not on the PR, so a bump to a Dockerfile, a compose file or a lock is never
  proven by the PR's own green run: preflight's image checks prove it before the
  merge, and the trunk run proves it before the preview deploys, never before
  `main` has it. And a PR
  that changes `pnpm-lock.yaml` leaves the pnpm store hash in `flake.nix` stale:
  `fetchPnpmDeps` is a fixed-output derivation, so a stale hash whose output already
  sits in the local store builds "successfully" instead of failing and naming the new
  one, and there is no Linux builder for this repository any more (qasimodo.com is
  gone). `scripts/nix-pnpm-hash.sh` computes the real value instead, against a fake
  hash in a `nixos/nix` container, and that value goes onto the bot's branch as a
  commit of its own, last, since Dependabot stops rebasing a branch once another
  commit is pushed to it. A bump that needs a code change is
  closed, and the upgrade gets a card and its own branch; when it is one package of a
  group, `@dependabot ignore <name>` on the group PR drops it instead, and that card
  also lifts the ignore (`docs/design/DECISIONS.md`, 2026-09-24).
- Four levels, in order. An **initiative** is a product and is permanent: five
  exist today (`Website`, `Hub`, `PigroCRM`, `Monorepo`, and `Vera`, whose code is in
  `letsrebase/vera`). A **project** is a
  release, or a body of work with an end, and it closes when it ships. A **project
  milestone** is a coherent outcome inside a release, not an issue: epics are never
  modelled as issues. An **issue** is one agent run and one worktree; its changes land
  on the open milestone's one draft PR, or on its own PR when no milestone is open
  (`docs/tracker.md` § The loop). The rest
  of the convention, from what a title says to which labels are legal, is in
  `docs/tracker.md`.
- **Every project always carries a lead.** A project created without a lead is
  incomplete. Membership beyond the lead is optional and not enforced
  (`docs/design/DECISIONS.md`, 2026-09-28: this used to require both of us as
  members too).
- **The assignee is a claim, and a card that is not yours stays untouched.** Both of
  us run agents against the same board, so the only thing keeping two of them off
  the same work is that field: you may work a card assigned to the account your
  session writes as (`get_user` with `"me"`, checked once per session), a card with
  no assignee that you filed yourself, or a card labelled `parallel` that nobody has
  claimed. Anything else gets a comment at most, never an assignee change, a status
  change, a branch or a PR, and being asked for it by name does not make it yours
  (`docs/tracker.md` § Who owns a card). Every issue is filed with an assignee for
  the same reason: an empty one reads as free, which is the one thing the weekly Snyk
  card, filed unassigned and `parallel`, means to say.
- An issue carries exactly one `type` label and exactly one `area:*` label, both from
  enforced groups, so Linear drops a second one silently. Priority is Linear's native
  field and never a label; effort is not recorded, since the team has estimates off.
- **The board is read before the first file changes, and the card is written while
  the work happens.** Before starting: the card for the thing itself, and the open cards
  next to it (same `area:*` in `started`, `unstarted` and `backlog`; same screen, route,
  table or file by name), so a neighbour in progress under the other person is not done
  twice and a neighbour in `Backlog` or `Todo` is linked rather than rediscovered. What
  the scan found, or that it found nothing, goes on the card first, in the same call
  that moves it. While working: the card never lags the work; a comment at every turn a
  reader could not infer (a finding, a change of scope, a wait), the PR URL the moment
  the PR opens, one line for the review and for a red run, and the closing evidence in a
  comment before or right after the merge. A card that has read `In Progress` all day
  with nothing under it is the other agent's only view of your work (`docs/tracker.md`
  § The loop).
- `In Review` is a status on the team, and nothing sets it by hand since 2026-09-16: a
  card whose PR is open reads `In Progress`, because the automation below puts it there.
- **Three moments always get a project update, and skipping one is a defect**: the
  project moves to `started`; a milestone's draft PR merges or a release tag ships; the
  last card is `Done`, with the project moved to Completed in the same step (or the
  update says what keeps it open). Between those, one is written when something changed
  that the issue list alone does not show.
  An update that only restates the board is noise (`docs/tracker.md` § The loop).
- Linear's GitHub app is **installed** on this org since 2026-09-09 (`linear-code`,
  every repository, granted by an owner of the GitHub org), and a branch or a PR carrying
  the issue id **does** link itself: PR #33 attached to REB-80 within 25 seconds.
  Moving a state is a separate mechanism, the team's own pull request automation in
  Linear's workflow settings, and since 2026-09-16 it is **on**: a PR opening on a
  branch that carries the id moves the card to `In Progress` (an `In Review` set before
  that fires is overwritten), and the merge moves it to `Done` (REB-247: `In Review` at
  17:30:40, `In Progress` at 17:30:43, `Done` at 17:46:42 as PR #161 merged). What stays
  by hand: the `In Progress` move before the branch exists, with the neighbour scan on
  the card; every comment, the closing evidence included, written before or right after
  the merge; `Canceled`; and the `In production` comment when a tag ships. An issue
  reference in a commit body is a pointer, not a link.
- **The procedure for Linear, PRs and CI is the workflow kit, written once in
  `tooling/workflow-kit/` and copied into every repository that uses it**: this one,
  the client repositories built from `tooling/client-repo-starter/` (whose script runs
  the kit's sync), and a founder's
  personal repositories (`docs/design/DECISIONS.md`, 2026-10-27). The kit's skills
  (`linear-ticket`, `linear-content`, `pr-creation`) and scripts read this
  repository's data from `.github/workflow.json` and its own steps from `docs/agents/`.
  A change to the kit is made in `tooling/workflow-kit/files/`, with `VERSION` bumped,
  and this repository is re-synced in the same pull request (`python3
  .github/kit/bin/kit.py sync --source tooling/workflow-kit`); `ci` fails when the copy
  here differs from its manifest. Another repository picks the change up with its own
  sync, in its own pull request; for a client repository already onboarded, file that
  sync as a Linear issue in its own team, never in `rebase`'s. `docs/tracker.md` stays
  this repository's own contract.

Find the issue before you start, check it is yours, move it as you go, and close it
only against evidence on the surface it is about. A defect you found and did not fix
gets filed before you finish.

## Skills an agent is handed

Skills are written in `.agents/skills/`, which Codex and other agents read, and
`kit.py sync` copies them into `.claude/skills/` for Claude Code; omp reads both and
collapses the identical copies. Never edit `.claude/skills/`: `ci` fails on a mirror
that differs. A copy and not a symlink, because Git for Windows checks a symlink out as
a plain text file unless the machine is in Developer Mode with `core.symlinks` on.

The workflow kit's three are `pr-creation` (branch, title, body, review and merge loop,
the hand-off to Linear), `linear-ticket` (the board workflow in one `save_issue` call,
the state changes, the API quirks) and `linear-content` (how an issue, a comment, a
closing comment or a project update is written). This repository's own steps for them
are in `docs/agents/` (the Greptile and CodeRabbit loop, paused since 2026-10-30 with both
bots off, REB-864; milestone branches; releases),
and its own skills sit beside them (`client-repo-onboarding`, `google-docs`,
`posthog-analytics`, `social-content`). They point at this file, `docs/tracker.md`,
`.github/workflow.json` and `docs/design/DECISIONS.md` and restate as little of them as
they can: the documents are the contract, the skills are the order of operations, and
where the two disagree the skill has the bug.

The Linear server is committed: `.mcp.json` (Claude Code, omp) and `.codex/config.toml`
(Codex) define it with no credential, and each person signs in on their own account the
first time (`/mcp` in Claude Code and omp, `codex mcp login linear-rebase`). The skills
prove the workspace with `get_workspace` before writing, since one machine often has
several Linear workspaces signed in.

## What a human decides, not you

The repository's licence and whether it goes public, the repository's name and owner,
domains, anything a client will read, and any production deploy or store submission.
Ask. Everything a tool or the repository itself can answer, look up instead of asking.

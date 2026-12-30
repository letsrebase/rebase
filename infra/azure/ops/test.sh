#!/usr/bin/env bash
# db-create against a PostgreSQL 18 whose administrator is not a superuser, as on Azure.
set -euo pipefail
cd "$(dirname "$0")"

image=rebase-ops:test network=rebase-ops-test-$$ db=rebase-ops-test-db-$$
cleanup() { docker rm -f "$db" >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build --quiet --tag "$image" . >/dev/null
docker network create "$network" >/dev/null
docker run --detach --name "$db" --network "$network" --env POSTGRES_PASSWORD=super postgres:18-alpine >/dev/null
until docker exec "$db" pg_isready -q -h 127.0.0.1 -U postgres; do sleep 0.3; done
docker exec "$db" psql -q -U postgres -c "CREATE ROLE platform_admin LOGIN CREATEDB CREATEROLE PASSWORD 'admin'"

ops() { docker run --rm --network "$network" -e PGHOST="$db" -e PGUSER=platform_admin -e PGPASSWORD=admin -e PGSSLMODE=disable -e DB_PASSWORD="$PASSWORD" "$image" "$@"; }
as() { docker run --rm --network "$network" -e PGHOST="$db" -e PGUSER="$1" -e PGPASSWORD="$2" -e PGSSLMODE=disable "$image" psql -X -q -tA -v ON_ERROR_STOP=1 -d "$3" -c "$4"; }
expect() { [ "$2" = "$3" ] || { echo "FAIL $1: expected '$3', got '$2'" >&2; exit 1; }; echo "ok   $1"; }
refused() { local what=$1; shift; if "$@" >/dev/null 2>&1; then echo "FAIL $what: it was allowed" >&2; exit 1; fi; echo "ok   $what"; }

PASSWORD="it's one" ops db-create hub unused --limit 7 --extension pg_trgm >/dev/null
expect "the role signs in, quote in the password included" "$(as hub "it's one" hub 'SELECT current_user')" hub
expect "it owns its database" "$(as hub "it's one" hub 'CREATE TABLE t (id int); SELECT count(*) FROM t')" 0
expect "the connection limit holds" "$(as hub "it's one" hub "SELECT rolconnlimit FROM pg_roles WHERE rolname = 'hub'")" 7
expect "the extension is there" "$(as hub "it's one" hub "SELECT extname FROM pg_extension WHERE extname = 'pg_trgm'")" pg_trgm

PASSWORD=two ops db-create hub_preview unused >/dev/null
refused "a preview cannot open the production database" as hub_preview two hub 'SELECT 1'
refused "production cannot open the preview's either" as hub "it's one" hub_preview 'SELECT 1'
refused "an ordinary role opens no database" as hub "it's one" hub 'CREATE DATABASE other'

PASSWORD=rotated ops db-create hub unused --limit 9 >/dev/null
expect "running it again rotates the password and keeps the data" "$(as hub rotated hub 'SELECT count(*) FROM t')" 0
refused "the old password is gone" as hub "it's one" hub 'SELECT 1'

PASSWORD=crm ops db-create pigrocrm unused --creates-databases >/dev/null
as pigrocrm crm pigrocrm 'CREATE DATABASE space_one'
as pigrocrm crm pigrocrm "CREATE ROLE pigrocrm_app LOGIN PASSWORD 'x'"
expect "the CRM's owner opens a space and its role" "$(as pigrocrm crm space_one 'SELECT current_database()')" space_one
refused "a bad name is refused" env PASSWORD=x ops db-create 'x; DROP' unused

docker run --rm "$image" /usr/sbin/sshd -t
echo "ok   sshd accepts its configuration"

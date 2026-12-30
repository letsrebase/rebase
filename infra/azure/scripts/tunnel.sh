#!/usr/bin/env bash
# A platform's database on localhost, through the maintenance shell and your own Azure
# sign-in. Leave it running and use psql, pg_dump or pg_restore from another terminal.
#
# usage: tunnel.sh [platform] [local port]
set -euo pipefail

platform=${1:-rebase} port=${2:-15432}
group=$platform-platform app=$platform-ops ssh_port=$((port + 1))

host=$(az postgres flexible-server show --resource-group "$group" --name "$platform-postgres" --query fullyQualifiedDomainName --output tsv)
az webapp create-remote-connection --resource-group "$group" --name "$app" --port "$ssh_port" >/dev/null &
trap 'kill %1 2>/dev/null || true' EXIT

until (exec 3<>"/dev/tcp/127.0.0.1/$ssh_port") 2>/dev/null; do kill -0 %1 2>/dev/null || { echo "tunnel.sh: az could not open the connection" >&2; exit 1; }; sleep 1; done
echo "PostgreSQL of $platform on localhost:$port. The password ssh asks for is Docker! (fixed by Azure, useless without your sign-in)."
# The host key is made at every build of the image, and the peer is this machine's own end.
ssh -N -p "$ssh_port" -L "$port:$host:5432" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1

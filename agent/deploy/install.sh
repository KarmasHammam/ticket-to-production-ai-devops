#!/usr/bin/env bash
# Installs or updates the AI agent as a permanent service. Run from the repository:
#   sudo bash agent/deploy/install.sh [existing boards.db]
# The agent has its own Linux user: it reads neither the Azure access nor the SSH key.
set -euo pipefail

[[ "$(id -u)" -eq 0 ]] || { echo "ERROR: run this script with sudo" >&2; exit 1; }
source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
database="${1:-}"
app=/opt/hackshield
state=/var/lib/hackshield-agent
secrets=/var/lib/hackshield/agent

id hs-ai >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin --home-dir /nonexistent --no-create-home hs-ai

# Deploy writes the secrets here, only the group hs-ai can read them
install -d -m 755 /var/lib/hackshield
install -d -o hs-deploy -g hs-ai -m 2750 "$secrets"
install -d -o hs-ai -g hs-ai -m 750 "$state"

systemctl stop hackshield-agent 2>/dev/null || true

if [[ -n "$database" && ! -e "$state/boards.db" ]]; then
  python3 - "$database" "$state/boards.db" <<'PY'
import sqlite3, sys
source, target = (sqlite3.connect(path) for path in sys.argv[1:])
source.backup(target)
source.close(); target.close()
PY
  chown hs-ai:hs-ai "$state/boards.db"
  echo "OK: memory of the agent imported"
fi

install -d -m 755 "$app"
rm -rf "$app/agent.new"
mkdir "$app/agent.new"
cp -r "$source_dir/src" "$source_dir/requirements.txt" "$app/agent.new/"
find "$app/agent.new" -name __pycache__ -prune -exec rm -rf {} +
chmod -R u=rwX,go=rX "$app/agent.new"
rm -rf "$app/agent"
mv "$app/agent.new" "$app/agent"

[[ -x "$app/venv/bin/python" ]] || python3 -m venv "$app/venv"
"$app/venv/bin/pip" install --quiet --disable-pip-version-check -r "$app/agent/requirements.txt"

install -m 644 "$source_dir/deploy/hackshield-agent.service" /etc/systemd/system/
systemctl daemon-reload
echo "OK: agent installed"
if [[ -s "$secrets/agent.env" ]]; then
  systemctl enable --now hackshield-agent
  echo "OK: agent started"
else
  echo "NEXT: run Ops sync-secrets, then: sudo systemctl enable --now hackshield-agent"
fi

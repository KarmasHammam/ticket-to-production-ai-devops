#!/usr/bin/env bash
# Installs Prometheus and Grafana on this machine, for local use only.
# Nothing is added to Azure. Run: sudo bash monitoring/install.sh
set -euo pipefail
[[ "$(id -u)" -eq 0 ]] || { echo "ERROR: run this script with sudo" >&2; exit 1; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DEBIAN_FRONTEND=noninteractive

apt-get update -qq
apt-get install -y -qq --no-install-recommends prometheus prometheus-blackbox-exporter curl gpg ca-certificates >/dev/null
echo "OK: Prometheus installed"

install -d -m 755 /opt/hackshield/monitoring /var/lib/hackshield
install -d -o hs-deploy -g hs-deploy -m 755 /var/lib/hackshield/trial
[[ -e /var/lib/hackshield/trial/targets.json ]] || echo '[]' | install -o hs-deploy -g hs-deploy -m 644 /dev/stdin /var/lib/hackshield/trial/targets.json
install -m 644 "$here/exporter.py" /opt/hackshield/monitoring/
install -m 644 "$here/hackshield-exporter.service" /etc/systemd/system/
install -m 644 "$here/prometheus.yml" /etc/prometheus/prometheus.yml
promtool check config /etc/prometheus/prometheus.yml >/dev/null

# Every service listens on this machine only
echo 'ARGS="--web.listen-address=127.0.0.1:9090 --storage.tsdb.retention.time=15d"' > /etc/default/prometheus
echo 'ARGS="--web.listen-address=127.0.0.1:9115 --config.file=/etc/prometheus/blackbox.yml"' > /etc/default/prometheus-blackbox-exporter
systemctl daemon-reload
systemctl enable -q hackshield-exporter prometheus prometheus-blackbox-exporter
systemctl restart hackshield-exporter prometheus-blackbox-exporter prometheus
echo "OK: metrics collected"

if ! command -v grafana-server >/dev/null; then
  install -d -m 755 /etc/apt/keyrings
  curl -fsSL --retry 5 --retry-all-errors https://apt.grafana.com/gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/grafana.gpg
  chmod 644 /etc/apt/keyrings/grafana.gpg
  echo "deb [signed-by=/etc/apt/keyrings/grafana.gpg] https://apt.grafana.com stable main" > /etc/apt/sources.list.d/grafana.list
  apt-get update -qq
  echo "Grafana is being downloaded, this takes a few minutes..."
  apt-get install -y grafana
fi
install -d -m 755 /etc/grafana/provisioning/datasources /etc/grafana/provisioning/dashboards /opt/hackshield/monitoring/dashboards
install -m 644 "$here/dashboard.json" /opt/hackshield/monitoring/dashboards/hackshield.json
cat > /etc/grafana/provisioning/datasources/hackshield.yml <<'YML'
apiVersion: 1
datasources:
  - name: HackShield
    uid: hackshield
    type: prometheus
    url: http://127.0.0.1:9090
    isDefault: true
YML
cat > /etc/grafana/provisioning/dashboards/hackshield.yml <<'YML'
apiVersion: 1
providers:
  - name: HackShield
    type: file
    options:
      path: /opt/hackshield/monitoring/dashboards
YML
# No account and no default password: anyone on this machine can look, nobody can change
install -d -m 755 /etc/systemd/system/grafana-server.service.d
cat > /etc/systemd/system/grafana-server.service.d/hackshield.conf <<'UNIT'
[Service]
Environment=GF_SERVER_HTTP_ADDR=127.0.0.1
Environment=GF_AUTH_ANONYMOUS_ENABLED=true
Environment=GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer
Environment=GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION=true
Environment=GF_AUTH_DISABLE_LOGIN_FORM=true
Environment=GF_ANALYTICS_REPORTING_ENABLED=false
Environment=GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH=/opt/hackshield/monitoring/dashboards/hackshield.json
UNIT
systemctl daemon-reload
systemctl enable -q grafana-server
systemctl restart grafana-server
for _ in $(seq 1 30); do
  curl -fs http://127.0.0.1:3000/api/health >/dev/null && { echo "OK: open http://localhost:3000"; exit 0; }
  sleep 2
done
echo "ERROR: Grafana does not answer, see: journalctl -u grafana-server -n 30" >&2
exit 1

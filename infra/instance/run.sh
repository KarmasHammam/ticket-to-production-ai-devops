#!/usr/bin/env bash
# Runs Terraform for ONE instance, with its own state.
# Usage: infra/instance/run.sh inv-e1 plan -out=inv-e1.tfplan
set -euo pipefail

instance="${1:-}"
shift || true

if [[ ! "$instance" =~ ^inv-[te][1-9][0-9]{0,8}$ ]]; then
  echo "ERROR: expected inv-t<number> or inv-e<number>" >&2
  exit 2
fi
if [[ $# -eq 0 ]]; then
  echo "ERROR: missing Terraform command" >&2
  exit 2
fi

# A delivered instance is destroyed only with its exact name as confirmation
if [[ "$instance" == inv-t* && "${HS_CONFIRM_DESTROY:-}" != "$instance" && " $* " =~ [[:space:]]-?-?destroy(=[a-z]+)?[[:space:]] ]]; then
  echo "ERROR: $instance is a delivered instance, destroy refused" >&2
  exit 3
fi

cd "$(dirname "${BASH_SOURCE[0]}")"

# Local use only: the pipeline provides these variables itself
env_file="$HOME/.config/hackshield/team.env"
if [[ -z "${ARM_CLIENT_ID:-}" && -f "$env_file" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$env_file"
  set +a
  unset AZDO_PAT OPENAI_API_KEY
fi

if [[ -z "${ADMIN_CIDR:-}" ]]; then
  # Two services and several tries: a short network cut must not stop a delivery
  for service in https://checkip.amazonaws.com https://api.ipify.org; do
    address="$(curl -4 -fsS --max-time 10 --retry 4 --retry-delay 3 --retry-all-errors "$service" | tr -d '[:space:]')" && break
  done
  ADMIN_CIDR="${address:?public address not found}/32"
fi
key_file="${SSH_PUBLIC_KEY_FILE:-$HOME/.ssh/hackshield_vm.pub}"

export TF_VAR_instance_id="$instance"
export TF_VAR_admin_cidr="$ADMIN_CIDR"
TF_VAR_ssh_public_key="$(cat "$key_file")"
export TF_VAR_ssh_public_key
# inv-t42 gives 42-1, inv-e1 gives e1-1
number="${instance:5}"
prefix="${instance:4:1}"
export TF_VAR_request_id="${REQUEST_ID:-$number}"
export TF_VAR_deployment_id="${DEPLOYMENT_ID:-${prefix#t}${number}-1}"
export TF_VAR_release_id="${RELEASE_ID:-none}"

# One working directory per instance, so states cannot be mixed
export TF_DATA_DIR="$PWD/.terraform/$instance"
export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-$HOME/.terraform.d/plugin-cache}"
mkdir -p "$TF_PLUGIN_CACHE_DIR"

terraform init -input=false -reconfigure \
  -backend-config="key=instances/${instance}.tfstate" >&2

exec terraform "$@"

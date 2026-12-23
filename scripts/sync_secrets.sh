#!/usr/bin/env bash
# Copies the secrets of the AI agent from Key Vault to a file only hs-ai can read.
# The values are never printed.
set -euo pipefail
umask 077

: "${KEY_VAULT:?}"
folder="${AGENT_SECRETS_DIR:-/var/lib/hackshield/agent}"
[[ -d "$folder" && -w "$folder" ]] || { echo "ERROR: $folder is missing or not writable"; exit 1; }

read_secret() {
  local value
  value="$(az keyvault secret show --vault-name "$KEY_VAULT" --name "$1" --query value -o tsv)"
  [[ "$value" =~ ^[[:graph:]]+$ ]] || { echo "ERROR: secret $1 is empty or invalid" >&2; return 1; }
  printf '%s' "$value"
}

model_key="$(read_secret openai-api-key)"
devops_token="$(read_secret agent-azdo-pat)"

draft="$(mktemp "$folder/.agent.env.XXXXXX")"
trap 'rm -f "$draft"' EXIT
printf 'AZURE_FOUNDRY_API_KEY=%s\nAZURE_DEVOPS_PAT=%s\n' "$model_key" "$devops_token" > "$draft"
chmod 640 "$draft"
mv "$draft" "$folder/agent.env"
trap - EXIT
echo "OK: 2 secrets synchronised for the AI agent"

#!/usr/bin/env bash
# Opens an Azure session and reads the SSH key from Key Vault, for this job only.
# AZURE_CONFIG_DIR and KEY_FILE must be in the temporary folder of the job.
set -euo pipefail
umask 077

: "${AZURE_CONFIG_DIR:?}" "${KEY_FILE:?}" "${KEY_VAULT:?}"

az login --service-principal -u "$ARM_CLIENT_ID" --password="$ARM_CLIENT_SECRET" \
  --tenant "$ARM_TENANT_ID" -o none
az account set -s "$ARM_SUBSCRIPTION_ID"

rm -f "$KEY_FILE"
az keyvault secret download --vault-name "$KEY_VAULT" --name ssh-private-key \
  --file "$KEY_FILE" --encoding utf-8 -o none
chmod 600 "$KEY_FILE"
ssh-keygen -y -f "$KEY_FILE" > "$KEY_FILE.pub"
echo "OK: Azure session opened, SSH key ready"

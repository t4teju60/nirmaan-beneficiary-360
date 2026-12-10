#!/usr/bin/env bash
# Delete every Azure resource of this deployment (one resource group). Billing stops; data is gone.
set -euo pipefail
RG=${RG:-nirmaan-rg}
az group delete -n "$RG" --yes --no-wait
echo "Deleting resource group $RG in the background."

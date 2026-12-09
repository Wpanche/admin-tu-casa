#!/usr/bin/env bash
# Genera el config.json de la página de venta: la URL del portal para el botón «Ingresar».
#
#   infra/escribir-config-landing.sh <ambiente> <archivo-salida>
set -euo pipefail

AMBIENTE="${1:?Indica el ambiente}"
SALIDA="${2:?Indica el archivo de salida}"
# shellcheck source=credenciales.sh
source "$(cd "$(dirname "$0")" && pwd)/credenciales.sh"

PORTAL="$(aws cloudformation describe-stacks --region us-east-1 --stack-name "tucasa-$AMBIENTE-edge" \
  --query "Stacks[0].Outputs[?OutputKey=='UrlApp'].OutputValue" --output text)"

python3 - "$SALIDA" "$PORTAL" <<'PY'
import json, sys
salida, portal = sys.argv[1:]
if not portal.startswith("https://"):
    sys.exit("La salida UrlApp del stack edge no existe")
with open(salida, "w", encoding="utf-8") as archivo:
    json.dump({"portalUrl": portal}, archivo, indent=2)
PY

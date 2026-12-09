#!/usr/bin/env bash
# Genera el config.json del frontend a partir de las salidas de los stacks.
#
#   infra/escribir-config.sh <ambiente> <archivo-salida>
set -euo pipefail

AMBIENTE="${1:?Indica el ambiente}"
SALIDA="${2:?Indica el archivo de salida}"
# shellcheck source=credenciales.sh
source "$(cd "$(dirname "$0")" && pwd)/credenciales.sh"
REGION="$AWS_REGION"

salida() {
  aws cloudformation describe-stacks --region "$3" --stack-name "tucasa-$AMBIENTE-$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

python3 - "$SALIDA" "$AMBIENTE" \
  "$(salida edge UrlApi us-east-1)" \
  "$REGION" \
  "$(salida identity UserPoolId "$REGION")" \
  "$(salida identity ClienteWebId "$REGION")" \
  "$(salida landing UrlLanding us-east-1 2>/dev/null || true)" <<'PY'
import json, sys
salida, ambiente, api, region, pool, cliente, landing = sys.argv[1:]
for nombre, valor in {"UrlApi": api, "UserPoolId": pool, "ClienteWebId": cliente}.items():
    if not valor or valor == "None":
        sys.exit(f"La salida {nombre} no existe")
config = {
    "apiUrl": f"{api}/api/v1",
    "cognito": {"region": region, "userPoolId": pool, "clientId": cliente},
    # Fuera de producción la versión nueva del portal se aplica sola, sin esperar al usuario.
    "actualizacionAutomatica": ambiente != "prod",
    # Página pública (stack landing, opcional): el portal enlaza la página de cada conjunto.
    "paginaPublicaUrl": landing if landing.startswith("https://") else None,
}
with open(salida, "w", encoding="utf-8") as archivo:
    json.dump(config, archivo, indent=2)
PY

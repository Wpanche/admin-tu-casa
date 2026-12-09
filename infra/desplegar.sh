#!/usr/bin/env bash
# Despliega un stack de infraestructura de tuCasa.
#
#   infra/desplegar.sh <ambiente> <stack>
#
# Stacks, en orden: ci, network, data, identity, messaging, compute, edge y landing (la página
# de venta, opcional; necesita edge porque reenvía /api/v1/publico/* a su URL de la API).
# Los parámetros se leen de infra/parametros/<ambiente>.json (no versionado; ver
# ambiente.example.json). El stack compute requiere ETIQUETA_IMAGEN con la etiqueta
# de una imagen ya publicada en ECR. Las credenciales salen del perfil de AWS CLI del
# ambiente (dev → zentro-dev; ver credenciales.sh).
set -euo pipefail

AMBIENTE="${1:?Indica el ambiente (dev | prod)}"
STACK="${2:?Indica el stack (network | data | identity | ci | messaging | compute | edge | landing)}"
DIR="$(cd "$(dirname "$0")" && pwd)"
PARAMETROS="$DIR/parametros/$AMBIENTE.json"
# shellcheck source=credenciales.sh
source "$DIR/credenciales.sh"
REGION="$AWS_REGION"
NOMBRE="tucasa-$AMBIENTE-$STACK"

[[ -f "$PARAMETROS" ]] || { echo "No existe $PARAMETROS" >&2; exit 1; }
[[ -f "$DIR/$STACK.yaml" ]] || { echo "Stack desconocido: $STACK" >&2; exit 1; }

# Sin dominio (solo dev), los parámetros con el valor «cloudfront» toman la URL de la
# distribución del stack edge. Mientras edge no existe valen https://pendiente.invalid y
# desplegar-todo.sh vuelve a desplegar identity y compute con la URL real.
URL_CLOUDFRONT="$(aws cloudformation describe-stacks --region us-east-1 --stack-name "tucasa-$AMBIENTE-edge" \
  --query "Stacks[0].Outputs[?OutputKey=='UrlApp'].OutputValue" --output text 2>/dev/null || true)"
[[ "$URL_CLOUDFRONT" == https://* ]] || URL_CLOUDFRONT="https://pendiente.invalid"

mapfile -t OVERRIDES < <(python3 - "$PARAMETROS" "$STACK" "$URL_CLOUDFRONT" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as archivo:
    valores = json.load(archivo).get(sys.argv[2], {})
for clave, valor in valores.items():
    if str(valor).startswith("<"):
        sys.exit(f"El parámetro {clave} aún tiene el valor de ejemplo")
    if valor == "cloudfront":
        valor = sys.argv[3]
    print(f"{clave}={valor}")
PY
)
OVERRIDES+=("Ambiente=$AMBIENTE")

PLANTILLA="$DIR/$STACK.yaml"
if [[ "$STACK" == "identity" ]]; then
  BUCKET="${BUCKET_ARTEFACTOS:?Define BUCKET_ARTEFACTOS para empaquetar la Lambda de mensajes}"
  PLANTILLA="$(mktemp --suffix=.yaml)"
  aws cloudformation package --region "$REGION" --template-file "$DIR/identity.yaml" \
    --s3-bucket "$BUCKET" --s3-prefix "$NOMBRE" --output-template-file "$PLANTILLA"
fi
if [[ "$STACK" == "compute" ]]; then
  OVERRIDES+=("EtiquetaImagen=${ETIQUETA_IMAGEN:?Define ETIQUETA_IMAGEN}")
fi
if [[ "$STACK" == "edge" || "$STACK" == "landing" ]]; then
  REGION="us-east-1"
fi
if [[ "$STACK" == "landing" ]]; then
  URL_API="$(aws cloudformation describe-stacks --region us-east-1 --stack-name "tucasa-$AMBIENTE-edge" \
    --query "Stacks[0].Outputs[?OutputKey=='UrlApi'].OutputValue" --output text 2>/dev/null || true)"
  [[ "$URL_API" == https://* ]] || { echo "Despliega primero el stack edge: landing usa su URL de la API" >&2; exit 1; }
  OVERRIDES+=("UrlApi=$URL_API")
fi

# Un stack cuya creación falló queda en ROLLBACK_COMPLETE, sin recursos, y no se puede
# actualizar: se borra para crearlo de nuevo.
ESTADO="$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$NOMBRE" \
  --query 'Stacks[0].StackStatus' --output text 2>/dev/null || true)"
if [[ "$ESTADO" == "ROLLBACK_COMPLETE" ]]; then
  echo "$NOMBRE quedó en ROLLBACK_COMPLETE (falló al crearse y no tiene recursos): se borra" >&2
  aws cloudformation delete-stack --region "$REGION" --stack-name "$NOMBRE"
  aws cloudformation wait stack-delete-complete --region "$REGION" --stack-name "$NOMBRE"
fi

# ROL_CLOUDFORMATION (salida RolCloudFormation del stack ci): rol de servicio con el que
# CloudFormation crea los recursos. Lo usa el flujo «Infraestructura» de GitHub Actions.
ROL=()
[[ -n "${ROL_CLOUDFORMATION:-}" ]] && ROL=(--role-arn "$ROL_CLOUDFORMATION")

if ! aws cloudformation deploy \
  --region "$REGION" \
  --stack-name "$NOMBRE" \
  --template-file "$PLANTILLA" \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
  --no-fail-on-empty-changeset \
  ${ROL[@]+"${ROL[@]}"} \
  --parameter-overrides "${OVERRIDES[@]}"; then
  echo "Recursos que fallaron en $NOMBRE:" >&2
  aws cloudformation describe-stack-events --region "$REGION" --stack-name "$NOMBRE" \
    --query "StackEvents[?contains(ResourceStatus,'FAILED')].[Timestamp,LogicalResourceId,ResourceStatusReason]" \
    --output table >&2 || true
  exit 1
fi

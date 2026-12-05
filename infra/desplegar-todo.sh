#!/usr/bin/env bash
# Despliega un ambiente completo de tuCasa, de la red a la primera migración.
#
#   infra/desplegar-todo.sh <ambiente>
#
# Orden: ci, network, data, identity, messaging, imagen del backend en ECR, compute, edge y
# migración de la base de datos con una tarea puntual de ECS. Cada stack se despliega con
# desplegar.sh y los parámetros de infra/parametros/<ambiente>.json (para dev con recursos
# mínimos, parte de parametros/dev-minimo.example.json).
#
# Variables:
#   BUCKET_ARTEFACTOS  bucket para empaquetar la Lambda del stack identity. Si no se define,
#                      se usa el que crea el stack ci (salida BucketArtefactos).
#   ETIQUETA_IMAGEN    imagen ya publicada en ECR. Si no se define, se construye la del commit
#                      actual para linux/arm64 y se publica (requiere docker con buildx; en un
#                      equipo x86 también QEMU).
#
# El frontend y las siguientes versiones del backend los publica el flujo de GitHub Actions
# «Desplegar» (ver infra/README.md).
set -euo pipefail

AMBIENTE="${1:?Indica el ambiente (dev | prod)}"
DIR="$(cd "$(dirname "$0")" && pwd)"
RAIZ="$(cd "$DIR/.." && pwd)"
# shellcheck source=credenciales.sh
source "$DIR/credenciales.sh"
REGION="$AWS_REGION"

salida() {
  aws cloudformation describe-stacks --region "$3" --stack-name "tucasa-$AMBIENTE-$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

echo "==> ci" >&2
"$DIR/desplegar.sh" "$AMBIENTE" ci
if [[ -z "${BUCKET_ARTEFACTOS:-}" ]]; then
  BUCKET_ARTEFACTOS="$(salida ci BucketArtefactos "$REGION")"
fi
export BUCKET_ARTEFACTOS

for STACK in network data identity messaging; do
  echo "==> $STACK" >&2
  "$DIR/desplegar.sh" "$AMBIENTE" "$STACK"
done

REPOSITORIO="$(salida ci RepositorioUri "$REGION")"
if [[ -z "${ETIQUETA_IMAGEN:-}" ]]; then
  if [[ -n "$(git -C "$RAIZ" status --porcelain)" ]]; then
    echo "Hay cambios sin confirmar: la imagen se etiqueta con el commit, confirma antes de desplegar" >&2
    exit 1
  fi
  ETIQUETA_IMAGEN="$(git -C "$RAIZ" rev-parse HEAD)"
  if aws ecr describe-images --region "$REGION" --repository-name "${REPOSITORIO#*/}" \
      --image-ids imageTag="$ETIQUETA_IMAGEN" >/dev/null 2>&1; then
    echo "==> La imagen $ETIQUETA_IMAGEN ya está en ECR" >&2
  else
    echo "==> Imagen del backend $ETIQUETA_IMAGEN (linux/arm64)" >&2
    aws ecr get-login-password --region "$REGION" \
      | docker login --username AWS --password-stdin "${REPOSITORIO%%/*}"
    docker buildx build --platform linux/arm64 --provenance=false \
      -t "$REPOSITORIO:$ETIQUETA_IMAGEN" --push "$RAIZ/backend"
  fi
fi
export ETIQUETA_IMAGEN

for STACK in compute edge; do
  echo "==> $STACK" >&2
  "$DIR/desplegar.sh" "$AMBIENTE" "$STACK"
done

# Sin dominio, la URL del frontend (*.cloudfront.net) solo se conoce al crear edge: identity y
# compute se vuelven a desplegar para que los enlaces de los correos y CORS la usen.
if grep -q '"cloudfront"' "$DIR/parametros/$AMBIENTE.json"; then
  for STACK in identity compute; do
    echo "==> $STACK (URL de CloudFront)" >&2
    "$DIR/desplegar.sh" "$AMBIENTE" "$STACK"
  done
fi

echo "==> Migración de la base de datos" >&2
CLUSTER="$(salida compute Cluster "$REGION")"
RED="awsvpcConfiguration={subnets=[$(salida network SubredesServicios "$REGION")],securityGroups=[$(salida compute GrupoSeguridadServicio "$REGION")],assignPublicIp=$(salida network IpPublicaServicios "$REGION")}"
TAREA="$(aws ecs run-task --region "$REGION" --cluster "$CLUSTER" --launch-type FARGATE \
  --task-definition "$(salida compute DefinicionTarea "$REGION")" --network-configuration "$RED" \
  --overrides '{"containerOverrides":[{"name":"backend","command":["python","-m","app.cli","migrar"]}]}' \
  --query 'tasks[0].taskArn' --output text)"
aws ecs wait tasks-stopped --region "$REGION" --cluster "$CLUSTER" --tasks "$TAREA"
CODIGO="$(aws ecs describe-tasks --region "$REGION" --cluster "$CLUSTER" --tasks "$TAREA" \
  --query 'tasks[0].containers[0].exitCode' --output text)"
[[ "$CODIGO" == "0" ]] || { echo "La migración terminó con código $CODIGO (ver los logs del grupo del stack compute)" >&2; exit 1; }

cat >&2 <<FIN
Listo. Aplicación: $(salida edge UrlApp us-east-1)  API: $(salida edge UrlApi us-east-1)/api/v1
Siguientes pasos:
  1. En GitHub, environment $AMBIENTE (si aún no están): AWS_ROLE_ARN=$(salida ci RolDespliegue "$REGION"),
     AWS_ROLE_INFRA_ARN=$(salida ci RolInfraestructura "$REGION") y AWS_REGION=$REGION.
  2. El flujo «Desplegar» publica el frontend (corre solo después de «Infraestructura»).
  3. Crea el primer SUPER_ADMIN con una tarea puntual (python -m app.cli crear-super-admin).
FIN

# Credenciales de AWS para los scripts de infra/. Se carga con `source` después de definir
# AMBIENTE.
#
# Desde una estación de trabajo se usa el perfil de AWS CLI del ambiente:
#   dev  → zentro-dev
# Otro perfil se elige con AWS_PROFILE. En GitHub Actions (o con llaves en el entorno) no se
# toca nada: valen las credenciales temporales que entrega OIDC.
#
# La región sale de AWS_REGION o, si no está, de la configuración del perfil.

declare -A PERFILES_AWS=([dev]="zentro-dev")

if [[ -z "${GITHUB_ACTIONS:-}" && -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  if [[ -z "${AWS_PROFILE:-}" && -n "${PERFILES_AWS[$AMBIENTE]:-}" ]]; then
    export AWS_PROFILE="${PERFILES_AWS[$AMBIENTE]}"
  fi
  if [[ -n "${AWS_PROFILE:-}" ]] && ! aws configure list-profiles | grep -qx "$AWS_PROFILE"; then
    echo "No existe el perfil de AWS CLI «$AWS_PROFILE». Créalo con: aws configure sso --profile $AWS_PROFILE (o aws configure --profile $AWS_PROFILE)" >&2
    exit 1
  fi
fi

if [[ -z "${AWS_REGION:-}" ]]; then
  AWS_REGION="$(aws configure get region 2>/dev/null || true)"
  export AWS_REGION
fi
[[ -n "${AWS_REGION:-}" ]] || { echo "Define AWS_REGION o la región del perfil ${AWS_PROFILE:-}" >&2; exit 1; }

# Muestra la cuenta antes de tocar nada, para no desplegar en la cuenta equivocada.
CUENTA_AWS="$(aws sts get-caller-identity --query Account --output text)" || {
  echo "Las credenciales de AWS no son válidas o vencieron${AWS_PROFILE:+ (si es SSO: aws sso login --profile $AWS_PROFILE)}" >&2
  exit 1
}
echo "AWS: cuenta $CUENTA_AWS, región $AWS_REGION${AWS_PROFILE:+, perfil $AWS_PROFILE}" >&2

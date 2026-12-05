#!/bin/sh
# LocalStack ejecuta este script cuando queda listo: crea el bucket de archivos del
# entorno local. El nombre sale de la variable S3_BUCKET del .env.
set -eu
: "${S3_BUCKET:?Define S3_BUCKET en .env}"
if awslocal s3api head-bucket --bucket "$S3_BUCKET" 2>/dev/null; then
  echo "Bucket $S3_BUCKET ya existe"
else
  awslocal s3 mb "s3://$S3_BUCKET"
fi

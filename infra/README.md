# Infraestructura de tuCasa (CloudFormation)

Todo se despliega en `us-east-1` (CloudFront exige ahí el WAF y el certificado del frontend,
y los stacks comparten valores mediante exportaciones, que son regionales).

| Stack | Plantilla | Contenido |
|---|---|---|
| `tucasa-<amb>-network` | `network.yaml` | VPC, subredes públicas y privadas en 2 zonas, NAT, endpoint de S3 |
| `tucasa-<amb>-data` | `data.yaml` | RDS PostgreSQL 16 (contraseña administrada en Secrets Manager, TLS obligatorio), bucket de archivos |
| `tucasa-<amb>-identity` | `identity.yaml` | User Pool de Cognito (solo invitación, MFA TOTP, correos por SES en español), cliente SPA, grupo `super-admin` |
| `tucasa-<amb>-ci` | `ci.yaml` | Repositorio ECR y rol de GitHub Actions por OIDC |
| `tucasa-<amb>-compute` | `compute.yaml` | ECS Fargate, ALB HTTPS, WAF regional |
| `tucasa-<amb>-edge` | `edge.yaml` | S3 + CloudFront del frontend, WAF global, registros DNS |

## Primer despliegue

1. Copia `parametros/ambiente.example.json` como `parametros/<amb>.json` y completa los valores
   (el archivo no se versiona). Requisitos previos: zona de Route 53, certificados ACM de la API y
   del frontend, identidad de SES verificada y un bucket para artefactos de CloudFormation.
2. Despliega en orden:

   ```bash
   export AWS_REGION=us-east-1 BUCKET_ARTEFACTOS=<bucket>
   infra/desplegar.sh dev network
   infra/desplegar.sh dev data
   infra/desplegar.sh dev identity
   infra/desplegar.sh dev ci
   ```

3. Publica la primera imagen del backend en ECR (lo hace el flujo de despliegue de GitHub Actions o
   `docker build` + `docker push`) y despliega el cómputo y el borde:

   ```bash
   ETIQUETA_IMAGEN=<sha> infra/desplegar.sh dev compute
   infra/desplegar.sh dev edge
   ```

4. Ejecuta las migraciones y crea el primer SUPER_ADMIN con una tarea puntual de ECS
   (`python -m app.cli migrar` y `python -m app.cli crear-super-admin --email … --nombre …`).
   No hay datos semilla.

Después, cada cambio en la rama principal lo despliega GitHub Actions: imagen → migraciones →
servicio ECS → frontend (con `config.json` generado por `escribir-config.sh`).

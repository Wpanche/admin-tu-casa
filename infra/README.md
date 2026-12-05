# Infraestructura de tuCasa (CloudFormation)

Todo se despliega en `us-east-1` (CloudFront exige ahí el WAF y el certificado del frontend,
y los stacks comparten valores mediante exportaciones, que son regionales).

| Stack | Plantilla | Contenido |
|---|---|---|
| `tucasa-<amb>-network` | `network.yaml` | VPC, subredes públicas y privadas en 2 zonas, NAT (opcional en dev), endpoint de S3 |
| `tucasa-<amb>-data` | `data.yaml` | RDS PostgreSQL 16 (contraseña administrada en Secrets Manager, TLS obligatorio), bucket de archivos |
| `tucasa-<amb>-identity` | `identity.yaml` | User Pool de Cognito (solo invitación, MFA TOTP, correos por SES en español), cliente SPA, grupo `super-admin` |
| `tucasa-<amb>-ci` | `ci.yaml` | Repositorio ECR y rol de GitHub Actions por OIDC |
| `tucasa-<amb>-compute` | `compute.yaml` | ECS Fargate, ALB HTTPS, WAF regional, tarea periódica programada con EventBridge Scheduler |
| `tucasa-<amb>-edge` | `edge.yaml` | S3 + CloudFront del frontend, WAF global, registros DNS |

## Credenciales

Los scripts de `infra/` toman las credenciales del perfil de AWS CLI del ambiente:

| Ambiente | Perfil |
|---|---|
| `dev` | `zentro-dev` |

Antes de desplegar, inicia sesión con ese perfil (si es SSO) y comprueba la cuenta:

```bash
aws sso login --profile zentro-dev
aws sts get-caller-identity --profile zentro-dev
```

Cada script imprime la cuenta, la región y el perfil antes de tocar nada. La región sale de
`AWS_REGION` o, si no está, de la del perfil. Para usar otro perfil, exporta `AWS_PROFILE`. En
GitHub Actions no se usa ningún perfil: el flujo asume el rol del stack `ci` por OIDC.

## Primer despliegue

1. Copia `parametros/ambiente.example.json` como `parametros/<amb>.json` y completa los valores
   (el archivo no se versiona). Requisitos previos: zona de Route 53, certificados ACM de la API y
   del frontend, identidad de SES verificada, un bucket para artefactos de CloudFormation y el
   secreto con la llave privada de notificaciones push:

   ```bash
   cd backend && uv run python -m app.cli llaves-vapid
   ```

   El comando imprime `llavePublica` y `llavePrivada`. Guarda la privada en Secrets Manager en
   un secreto con el campo `llavePrivada` y anota su ARN en `SecretoVapid`; la pública va en
   `LlavePublicaVapid`. Si cambias las llaves, los dispositivos deben suscribirse de nuevo.
2. Despliega en orden:

   ```bash
   export AWS_REGION=us-east-1 BUCKET_ARTEFACTOS=<bucket>   # perfil zentro-dev por defecto en dev
   infra/desplegar.sh dev network
   infra/desplegar.sh dev data
   infra/desplegar.sh dev identity
   infra/desplegar.sh dev ci
   ```

3. Publica la primera imagen del backend en ECR (lo hace el flujo de despliegue de GitHub Actions o
   `docker buildx build --platform linux/arm64 --push`, porque las tareas corren en Graviton;
   para iniciar sesión en ECR desde tu equipo:
   `aws ecr get-login-password --profile zentro-dev --region us-east-1 | docker login --username AWS --password-stdin <cuenta>.dkr.ecr.us-east-1.amazonaws.com`)
   y despliega el cómputo y el borde:

   ```bash
   ETIQUETA_IMAGEN=<sha> infra/desplegar.sh dev compute
   infra/desplegar.sh dev edge
   ```

4. Ejecuta las migraciones y crea el primer SUPER_ADMIN con una tarea puntual de ECS
   (`python -m app.cli migrar` y `python -m app.cli crear-super-admin --email … --nombre …`).
   No hay datos semilla.

5. Saca la cuenta de SES del modo *sandbox* (solicitud a AWS) antes de invitar usuarios reales:
   en *sandbox* solo se entregan correos a direcciones verificadas. La API envía los avisos
   (solicitudes de cambio, ocupantes, vencimientos de mascotas) desde la identidad de SES que
   exporta el stack de identidad.

## Ambiente de desarrollo con recursos mínimos

`parametros/dev-minimo.example.json` trae dev con los tamaños más pequeños y **sin dominio**.
Solo hay que completar los valores entre `<>`, que dependen de la cuenta: SES, VAPID, versión de
PostgreSQL y repositorio. No hacen falta dominio, certificados ACM ni zona de Route 53.

| Recurso | Producción | Dev mínimo |
|---|---|---|
| Dominio | propio, con certificados ACM y Route 53 | ninguno: frontend y API en `https://<id>.cloudfront.net` |
| Balanceador | público con HTTPS | interno, HTTP dentro de la VPC; CloudFront le llega por un *VPC origin* privado |
| NAT | una por zona | ninguna (`SinNat=true`): las tareas usan las subredes públicas con IP pública y solo aceptan tráfico del balanceador; RDS sigue en las privadas, sin salida a internet |
| WAF (API y CloudFront) | sí | no (`ConWaf=false` en `compute` y `edge`) |
| RDS | según carga | `db.t4g.micro`, 20 GB gp3, una zona, 1 día de respaldo, sin Performance Insights |
| Fargate (ARM64) | según carga | API y worker con 1 tarea cada uno, 0,25 vCPU y 512 MB |
| Container Insights | sí | no (`MonitoreoDetallado=false`) |
| Logs | según política | 7 días |

Las plantillas no permiten nada de esto con `Ambiente=prod`: sin dominio, `SinNat=true` y
`ConWaf=false` fallan al desplegar.

### Sin dominio

- El stack `edge` sin `DominioApp` crea la distribución con el certificado de CloudFront. Envía
  `/api/*` al balanceador interno sin cache, con todos los métodos y cabeceras salvo `Host`, y
  sin compresión, para no retener el flujo de eventos (SSE). El frontend llama a la API en el
  mismo origen: `https://<id>.cloudfront.net/api/v1`.
- La URL `*.cloudfront.net` solo se conoce al crear `edge`. Por eso, en `dev.json`,
  `UrlAplicacion` (identity y compute) y `OrigenesCors` valen `cloudfront`: `desplegar.sh` los
  reemplaza por la URL de la distribución. `desplegar-todo.sh` vuelve a desplegar `identity` y
  `compute` cuando `edge` ya existe.
- SES no necesita dominio: verifica un correo (`aws ses verify-email-identity`), usa su ARN en
  `IdentidadSes` y ese mismo correo en `CorreoRemitente`. En el *sandbox* de SES solo llegan
  correos a direcciones verificadas.
- Las rutas del frontend se resuelven con una CloudFront Function, sin respuestas de error de la
  distribución, para que los 403 y 404 de la API lleguen tal cual.

### Costo

El costo estimado es de unos USD 57 al mes en us-east-1, sin impuestos ni tráfico alto.
Desglose aproximado:

- balanceador: 17;
- RDS: 14;
- Fargate: 15;
- 2 IPv4 públicas de las tareas: 7;
- Secrets Manager, logs, S3, CloudFront, SQS y ECR: 4.

Frente a producción ahorra unos USD 60 al mes: NAT, WAF, IP públicas del balanceador y Route 53.

### Despliegue

Para desplegarlo todo de una vez:

```bash
cp infra/parametros/dev-minimo.example.json infra/parametros/dev.json   # y completa los <>
export AWS_REGION=us-east-1 BUCKET_ARTEFACTOS=<bucket>                    # perfil zentro-dev
infra/desplegar-todo.sh dev
```

El script hace, en orden:

1. despliega `network`, `data`, `identity`, `ci` y `messaging`;
2. construye y publica en ECR la imagen del commit actual para linux/arm64, salvo que se pase
   `ETIQUETA_IMAGEN`;
3. despliega `compute` y `edge`;
4. sin dominio, vuelve a desplegar `identity` y `compute` con la URL de CloudFront;
5. corre la migración con una tarea puntual.

Al terminar, imprime la URL de la aplicación y los valores de `AWS_ROLE_ARN` y `AWS_REGION` para
el environment de GitHub. Luego, el flujo «Desplegar» publica el frontend y las versiones
siguientes.

En un ambiente que ya existía, vuelve a desplegar primero `network`, porque exporta las subredes,
la IP pública de las tareas y el CIDR de la VPC. Después despliega `compute` antes que
`identity`, porque `compute` deja de importar la URL de la aplicación desde `identity`.

## Tareas periódicas

`compute.yaml` crea la definición de tarea `tucasa-<amb>-tareas`, que ejecuta
`python -m app.cli tareas-periodicas` con la frecuencia del parámetro `FrecuenciaTareas`:
vence las solicitudes de cambio sin resolver, recuerda a los consejeros las que siguen
pendientes, vence las autorizaciones de visita, cierra los arriendos terminados, avisa los
vencimientos de vacunas y pólizas de mascotas, anonimiza los datos de visitantes y del personal
de trasteos fuera del plazo de retención del conjunto y despacha la cola de correos.
En parqueaderos alerta los tiempos excedidos, vence los avisos de "voy llegando", termina los
préstamos de celdas y las asignaciones por sorteo vencidas, concilia con Wompi los pagos que
siguen pendientes (y anula los enlaces vencidos) y anonimiza las placas de visitantes con el
mismo plazo de retención. Para que las alertas de tiempo excedido lleguen a tiempo conviene
una frecuencia de 5 minutos (`FrecuenciaTareas = rate(5 minutes)`).

## Recaudo con Wompi y eventos en tiempo real

Cada conjunto registra sus llaves de Wompi en la pestaña **Recaudo** de la configuración. La
API guarda la llave privada y los secretos de eventos e integridad en Secrets Manager bajo
`tucasa/<amb>/wompi/…` (el rol de la tarea solo puede crear y leer secretos con ese prefijo;
cada cambio aprobado crea un secreto nuevo y la base de datos guarda solo su referencia).
En el panel de Wompi del comercio del conjunto se configura la URL de eventos:

```
https://<DominioApi>/api/v1/webhooks/wompi/<id del conjunto>
```

La ruta no lleva sesión: la API verifica la firma del evento con el secreto de eventos,
descarta los repetidos y confirma el estado consultando la transacción en Wompi. Prueba
primero con las llaves de *sandbox* (modo PRUEBAS) antes de pasar a producción.

El mapa de portería y "Mi parqueadero" se actualizan con Server-Sent Events
(`GET /api/v1/eventos`). La API publica con `pg_notify` y cada tarea de ECS escucha con una
conexión propia; el ALB tiene 60 s de inactividad máxima y el flujo envía un mantenimiento
cada 15 s (`SSE_KEEPALIVE_SEGUNDOS`).

## Limpieza de secretos reemplazados

Cada cambio de credenciales (Wompi, Factus, secreto de firma de una app de domicilios) crea un
secreto nuevo y la base pasa a referenciarlo; el anterior queda sin uso. La tarea periódica
`secretosReemplazados` lista los secretos de esas familias, descarta los que la base aún
referencia (configuración vigente o solicitud sin aplicar) y los creados hace menos de 24 horas,
y programa el borrado del resto con una ventana de recuperación de `DiasRecuperacionSecretos`
días (7 a 30). Mientras dura la ventana se puede restaurar con
`aws secretsmanager restore-secret --secret-id <nombre>`. El rol de la tarea solo puede borrar
bajo `tucasa/<amb>/{wompi,factus,domicilios}/` y nunca sin ventana de recuperación.

## Cómputo en ARM64

Las tres definiciones de tarea (API, worker y tareas periódicas) usan Fargate en Graviton
(`ARM64`), cerca de un 20 % más barato que x86. La imagen se construye para `linux/arm64`; el
flujo de despliegue lo hace con QEMU y `docker buildx`.

## Integración abierta de domicilios

El SUPER_ADMIN registra cada app de domicilios en la consola de plataforma con su URL de
eventos (https). La API genera el secreto de firma, lo guarda en Secrets Manager bajo
`tucasa/<amb>/domicilios/…` y lo muestra una sola vez; la base de datos guarda solo su
referencia. La app llama sin sesión a:

```
https://<DominioApi>/api/v1/integraciones/domicilios/<id de la app>/vinculaciones
https://<DominioApi>/api/v1/integraciones/domicilios/<id de la app>/eventos
```

Cada petición, en las dos direcciones, lleva `X-TuCasa-Marca` (segundos Unix) y
`X-TuCasa-Firma: sha256=<HMAC-SHA256(secreto, "<marca>.<cuerpo>")>`; se rechaza una marca con
más de 5 minutos de diferencia. El worker envía los avisos `domicilio.ingreso` y
`domicilio.salida` con reintentos (`DOMICILIOS_MAX_INTENTOS`, `DOMICILIOS_MAX_MINUTOS_REINTENTO`).

## Llamadas de portería

Las llamadas de audio usan Amazon Chime SDK Meetings en la región del stack (el rol de la
tarea tiene `chime:CreateMeeting`, `chime:CreateAttendee` y `chime:DeleteMeeting`). No se graba
el audio. La política de seguridad de contenido del frontend permite las conexiones a
`*.chime.aws`, y la cabecera `Permissions-Policy` limita la cámara (lector de QR) y el
micrófono a la propia aplicación. Cada ejecución es idempotente.

Después, cada cambio en la rama principal lo despliega GitHub Actions: imagen → migraciones →
servicio ECS → frontend (con `config.json` generado por `escribir-config.sh`).

# tuCasa — Administración de Propiedad Horizontal (Colombia)

> **Estado:** planeación. Este repositorio aún no contiene código; este documento es la hoja de ruta del MVP.

tuCasa es una plataforma SaaS **multi-tenant** para la gestión operativa, financiera y comunitaria de conjuntos residenciales y edificios sometidos al régimen de Propiedad Horizontal en Colombia.

- **Ley 675 de 2001** — Régimen de Propiedad Horizontal (coeficientes, expensas, asamblea).
- **Ley 1581 de 2012** — Protección de Datos Personales (Habeas Data).

**Arquitectura:** frontend **Angular** (SPA/PWA) + backend **FastAPI** (API REST) + **PostgreSQL** + **Amazon Cognito** (identidad y JWT).

---

## Tabla de contenido

1. [Visión y principios](#1-visión-y-principios)
2. [Alcance del MVP](#2-alcance-del-mvp)
3. [Stack tecnológico](#3-stack-tecnológico)
4. [Autenticación, roles y control de acceso](#4-autenticación-roles-y-control-de-acceso)
5. [Modelo de datos](#5-modelo-de-datos)
6. [Reglas de negocio](#6-reglas-de-negocio)
7. [Arquitectura y estructura del proyecto](#7-arquitectura-y-estructura-del-proyecto)
8. [Plan de construcción por fases](#8-plan-de-construcción-por-fases)
9. [Criterios de aceptación (Definition of Done)](#9-criterios-de-aceptación-definition-of-done)
10. [Ajustes al requerimiento original](#10-ajustes-al-requerimiento-original)
11. [Decisiones](#11-decisiones)
12. [Convenciones de desarrollo](#12-convenciones-de-desarrollo)
13. [Investigación: integraciones y módulos propuestos](#13-investigación-integraciones-y-módulos-propuestos)

---

## 1. Visión y principios

| Principio | Qué significa en la práctica |
|---|---|
| **Multi-tenant estricto** | Una sola base de datos PostgreSQL con aislamiento lógico por `conjunto_id`. Ninguna consulta transaccional se ejecuta sin ese filtro. |
| **Mobile-first para portería y residentes** | Tablets en portería con botones grandes, y la experiencia de residentes pensada primero para el celular (PWA instalable). |
| **Desktop-first para administración** | Tablas, filtros, importación masiva y conciliación pensadas para pantalla grande. |
| **Baja fricción en portería** | Registrar una visita o un domicilio debe tomar **menos de 15 segundos** y **3 clics o menos** desde la pantalla principal. |
| **Cumplimiento legal por diseño** | Coeficientes, mora, imputación de pagos y Habeas Data están en la lógica del backend, no solo en la interfaz. |

---

## 2. Alcance del MVP

| # | Módulo | Usuarios principales | Prioridad |
|---|---|---|---|
| 0 | Núcleo: conjuntos, unidades, residentes, vehículos, mascotas (vacunas y pólizas), revisor fiscal, autenticación y Habeas Data | Admin | Base |
| 1 | Portería y control de acceso (QR, visitas, correspondencia, minuta, trasteos, llamada al residente por la app) | Guarda, Residente | **Alta** |
| 2 | Cartera y recaudo (cuentas de cobro, mora con tope legal, fondo de imprevistos, pagos, recaudo referenciado, conciliación, paz y salvo y certificado de deuda) | Admin, Residente | **Alta** |
| 3 | Comunicados y PQRS | Admin, Residente | Media |
| 4 | Zonas comunes y reservas | Admin, Residente | Media |
| 5 | Repositorio documental | Admin, Residente | Media |
| 6 | Documentos PDF y envío por correo (cuentas de cobro, recibos de pago) | Admin, Residente | **Alta** |
| 7 | Plataforma SaaS: suscripción por conjunto según cantidad de viviendas | Super Admin | Media |
| 8 | Parqueaderos: ocupación en tiempo real, asignación temporal a visitantes, aviso de llegada del residente y **cobro al visitante** con pago en línea (Wompi) | Guarda, Residente, Admin | **Alta** |
| 9 | Transparencia: propietarios auditores, registro de egresos con soporte e informes periódicos para la comunidad de propietarios | Auditor, Consejo, Propietarios, Admin | **Alta** |
| 10 | Convivencia: proceso de sanciones con debido proceso y cobro de multas en firme | Admin, Consejo, Residente | Media |
| 11 | Mantenimientos, contratos de proveedores y pólizas con alertas de vencimiento | Admin, Consejo | Media |
| 12 | Integraciones contables: exportación al software del contador y facturación electrónica de ingresos gravados | Admin, contador | Media |

**Fuera del alcance del MVP:** cámaras de lectura automática de placas (LPR, pendiente), login para visitantes (el residente registra la visita), contabilidad completa (PUC y causación: se exporta al software del contador), facturación electrónica de las cuotas de administración (la DIAN no la exige) y de la suscripción, nómina, app nativa, **WhatsApp** (pendiente: los avisos van por notificaciones push y correo; la interfaz queda definida en `NotificationService`). La pasarela **Wompi sí entra** en el MVP para el cobro de parqueadero de visitantes.

---

## 3. Stack tecnológico

### Frontend

| Capa | Tecnología | Notas |
|---|---|---|
| Framework | **Angular** (última versión estable) + **TypeScript** en modo `strict` | Componentes *standalone*, **signals**, detección de cambios *zoneless*, control de flujo nativo (`@if`, `@for`) |
| UI | **Angular Material / CDK** + **Tailwind CSS** | Material para componentes (tablas, formularios, diálogos, selector de fechas) con un tema propio de tuCasa; Tailwind para layout y espaciado |
| Formularios | Reactive Forms tipados | Validación espejo de los esquemas del backend |
| Cliente HTTP | Cliente TypeScript **generado desde el OpenAPI** de FastAPI | Tipos de extremo a extremo sin duplicarlos a mano |
| Autenticación | **`aws-amplify/auth`** (solo la librería, sin componentes visuales) contra Cognito | Pantallas propias de tuCasa; login con SRP, retos de MFA y renovación de tokens |
| PWA | `@angular/pwa` (service worker) | Instalable en las tablets de portería y en los celulares |
| QR | `angularx-qrcode` (generar) + `@zxing/ngx-scanner` (escanear con la cámara) | |
| Pruebas | **Vitest** (unitarias) + **Playwright** (E2E) | |

### Backend

| Capa | Tecnología | Notas |
|---|---|---|
| Framework | **FastAPI** sobre **Python 3.12+** | API REST versionada en `/api/v1`, documentación OpenAPI automática |
| Acceso a datos | **psycopg 3** (async) + `psycopg_pool`, **sin ORM** | SQL explícito y parametrizado dentro de repositorios. Las filas se convierten en *dataclasses* inmutables del dominio |
| Migraciones | Archivos **SQL versionados** (`backend/migrations/NNNN_nombre.sql`) con un ejecutor propio | Tabla `schema_migrations` con *checksum* (un archivo ya aplicado no se puede editar), una transacción por archivo y `pg_advisory_lock` para que dos despliegues no migren a la vez |
| Validación | **Pydantic v2** | Esquemas de entrada y salida por módulo |
| Identidad | **Amazon Cognito User Pool** | Registro, contraseñas, recuperación, MFA y protección contra ataques quedan a cargo de Cognito |
| Autorización | Validación de **JWT de Cognito** (`PyJWT` + JWKS en caché) | El backend no guarda contraseñas ni emite tokens |
| SDK de AWS | **boto3** | Crear e invitar usuarios en Cognito, S3, SES |
| Base de datos | **PostgreSQL** en **Amazon RDS** | Zona horaria de negocio: `America/Bogota` |
| Archivos | **Amazon S3** (`boto3`) | Buckets privados y URLs firmadas: comprobantes, fotos de paquetes y minuta, PDFs |
| Email | **Amazon SES** | Detrás de `NotificationService`; el mismo que usa Cognito. Soporta adjuntos PDF |
| PDF | **WeasyPrint** + plantillas **Jinja2** (HTML/CSS) | Cuentas de cobro, recibos de pago y facturas de suscripción |
| Cola de trabajos | **Amazon SQS** + *worker* en ECS | Generación de PDFs y envío de correos en segundo plano, con reintentos |
| Notificaciones push | **Web Push** (estándar del navegador, llaves VAPID) desde la PWA | Necesarias para avisos inmediatos: "voy llegando", visitante en portería, mover vehículo. Funcionan en Android y en iPhone con la app instalada en la pantalla de inicio |
| WhatsApp | Interfaz abstracta en `NotificationService`, **sin proveedor en el MVP** | Pendiente de decisión (sección 13.5). Los avisos van por Web Push y correo |
| Llamadas desde portería | **WebRTC** con **Amazon Chime SDK** (solo audio) | La tablet de portería llama al residente por la app; la llamada suena como notificación push. Si no contesta, se sigue el protocolo del conjunto |
| Facturación electrónica | Factus (proveedor tecnológico autorizado por la DIAN), API v2, detrás del puerto `ProveedorFacturacion` | Solo para ingresos gravados (sección 6.22). Cada conjunto usa su propia cuenta y NIT |
| IA (revisión de fraude) | **Modelos Claude en Amazon Bedrock**, consumidos con el SDK oficial de Anthropic para Bedrock | Solo en conjuntos donde el SUPER_ADMIN habilite el módulo (sección 6.17). Lectura de PDFs e imágenes de soportes y salidas estructuradas con esquema |
| Tiempo real | **Server-Sent Events (SSE)** desde FastAPI + `LISTEN/NOTIFY` de PostgreSQL | El mapa de parqueaderos y las alertas de portería se actualizan sin recargar. `LISTEN/NOTIFY` reparte los eventos entre los contenedores del API sin agregar otro servicio. En Angular se consume con `@microsoft/fetch-event-source`, que permite enviar el token en el encabezado (el `EventSource` nativo no lo permite) |
| Pagos | **Wompi** (cuotas y parqueadero), **llave Bre-B directa** a la cuenta bancaria del conjunto y carga de comprobante | Cada conjunto elige qué canales habilita. Wompi usa la cuenta de comercio del propio conjunto. Cualquier cambio en los canales requiere aprobación del consejo (sección 6.12) |
| Tareas programadas | Endpoints `/api/v1/cron/*` protegidos con `CRON_SECRET`, invocados por **EventBridge Scheduler** | Evita duplicar ejecuciones con varios contenedores |
| Gestión de dependencias | **uv** | |
| Calidad | **ruff** (lint y formato) + **mypy** + **pytest** | |

### Infraestructura en AWS

Todo el sistema corre en **AWS**, en la región **`us-east-1`** (N. Virginia): menor costo, todos los servicios disponibles y buena latencia desde Colombia. Estados Unidos figura entre los países con nivel adecuado de protección de datos según la SIC, lo que habilita la transferencia internacional bajo la Ley 1581 (debe declararse en la política de tratamiento de datos).

| Componente | Servicio de AWS | Notas |
|---|---|---|
| Frontend (Angular) | **S3 + CloudFront** | Sitio estático con HTTPS. La política **CSP** y demás encabezados de seguridad se aplican con una *response headers policy* de CloudFront |
| Backend (FastAPI) | **ECS Fargate** detrás de un **Application Load Balancer** | Contenedores sin administrar servidores; imágenes en **ECR** |
| Base de datos | **RDS PostgreSQL** | En subred privada, cifrada, con backups automáticos. Multi-AZ en producción |
| Archivos | **S3** (bucket privado) | Comprobantes, fotos, PDFs; acceso solo con URLs firmadas |
| Identidad | **Cognito User Pool** + Lambda *Custom Message* | Ver [sección 4.1](#41-autenticación-con-amazon-cognito) |
| Email | **SES** con dominio propio (SPF, DKIM, DMARC) | Lo usan Cognito y el `NotificationService` |
| Trabajos en segundo plano | **SQS** (con cola de mensajes fallidos) + servicio **worker** en ECS Fargate | Misma imagen del backend con otro comando; genera PDFs y envía correos |
| Eventos de correo | **SES → SNS → SQS** | Entregas, rebotes y quejas, para dejar evidencia del envío |
| Tareas programadas | **EventBridge Scheduler** | Invoca los endpoints `/api/v1/cron/*` con el `CRON_SECRET` |
| Secretos | **Secrets Manager** | Credenciales de la base de datos, `CRON_SECRET` y las **llaves de Wompi de cada conjunto** (`tucasa/<ambiente>/wompi/<conjunto_id>`) |
| Protección | **AWS WAF** en CloudFront y en el ALB | Reglas administradas contra ataques comunes y límite de peticiones en el API |
| DNS y certificados | **Route 53** + **ACM** | Dominio de tuCasa y subdominio del API |
| Llamadas de portería | **Amazon Chime SDK** (WebRTC, solo audio) | Llamada de la tablet al residente por la app, sin grabación. Se paga por minuto de uso |
| IA | **Amazon Bedrock** (modelos Claude) | Usado solo por el worker para la revisión de fraude; los datos no salen de AWS. Permiso IAM limitado al modelo configurado |
| Logs y alarmas | **CloudWatch** | Logs del backend, alarmas de errores 5xx, CPU y conexiones de base de datos |

**Red:** una VPC con subredes públicas (solo el ALB) y privadas (ECS y RDS). La base de datos no es accesible desde internet.

**Permisos:** el backend usa un **rol IAM** con los permisos mínimos (operaciones administrativas de Cognito sobre su User Pool, lectura y escritura en su bucket, envío por SES, lectura de sus secretos). No hay llaves de AWS en el código ni en variables de entorno.

**Ambientes:** `dev` y `prod` para el MVP (se agrega `staging` cuando haya clientes en producción). Cada ambiente tiene su propio User Pool, base de datos y bucket.

**Infraestructura como código:** todo se declara con **AWS CloudFormation** (plantillas YAML) en `infra/`, dividido en *stacks* que se despliegan en orden:

| Stack | Recursos |
|---|---|
| `network` | VPC, subredes públicas y privadas, NAT, *security groups* |
| `data` | RDS PostgreSQL, bucket S3 de archivos, secretos de la base de datos |
| `identity` | Cognito User Pool, app client, grupo `super-admin`, Lambda *Custom Message*, SES (identidad de dominio, *configuration set*) |
| `messaging` | Colas SQS (trabajos y eventos de correo) con sus colas de fallidos, tópico SNS de eventos de SES |
| `compute` | ECR, clúster ECS, servicios `api` y `worker`, ALB, roles IAM, logs y alarmas de CloudWatch |
| `edge` | Bucket del frontend, CloudFront con *response headers policy* (CSP), WAF, certificados ACM y registros de Route 53 |
| `scheduler` | Programaciones de EventBridge Scheduler |

- Los *stacks* se comunican con **exports/imports** (por ejemplo, `compute` importa las subredes de `network`).
- Un archivo de parámetros por ambiente: `infra/parameters/dev.json` y `infra/parameters/prod.json`.
- Despliegue con `aws cloudformation deploy` usando **change sets** (se revisan los cambios antes de aplicarlos) y protección contra borrado en los *stacks* `data` e `identity`.
- **`cfn-lint`** valida las plantillas en cada PR.
- El código de la Lambda *Custom Message* se empaqueta con `aws cloudformation package`.

**Despliegue continuo (GitHub Actions):** la conexión a AWS se hace con OIDC, sin llaves guardadas en GitHub.
- **Infraestructura:** `cfn-lint` → change set → aprobación manual en `prod` → ejecución.
- **Backend:** pruebas → imagen Docker → ECR → migraciones SQL (tarea única en ECS) → actualización de los servicios `api` y `worker` en ECS.
- **Frontend:** pruebas → `ng build` → subida a S3 → invalidación de CloudFront.

**Desarrollo local:** `docker-compose.yml` levanta PostgreSQL, LocalStack (emulador de S3 y Secrets Manager), el API y el frontend con un solo `docker compose up -d` (ver «Entorno local con Docker» en la sección 12). Cognito no tiene emulador oficial, así que en local se usa el User Pool de `dev`. En las pruebas automáticas el backend valida tokens firmados con una llave local en lugar de llamar a Cognito.

---

## 4. Autenticación, roles y control de acceso

### 4.1 Autenticación con Amazon Cognito

**Cognito resuelve quién es el usuario y guarda las credenciales. tuCasa resuelve qué puede hacer.** Todas las pantallas son **propias de tuCasa** (Angular, con la marca de tuCasa y en español). No se usan las pantallas de AWS (Managed Login / Hosted UI) en ningún flujo.

| Responsabilidad | Motor (backend de identidad) | Pantalla |
|---|---|---|
| Contraseñas, política de complejidad, hash | Cognito | tuCasa |
| Inicio de sesión | Cognito (SRP) | tuCasa |
| Contraseña temporal y cambio obligatorio en el primer ingreso | Cognito (reto `NEW_PASSWORD_REQUIRED`) | tuCasa |
| Recuperación de contraseña ("olvidé mi contraseña") | Cognito (código por email) | tuCasa |
| Cambio de contraseña con sesión iniciada | Cognito | tuCasa |
| Verificación y cambio de email | Cognito (código por email) | tuCasa |
| MFA por app autenticadora (TOTP): obligatorio para `SUPER_ADMIN` y `ADMIN`, opcional para el resto | Cognito | tuCasa |
| Bloqueo temporal por intentos fallidos de inicio de sesión | Cognito, plan **Essentials** | Mensajes en tuCasa |
| Emisión y renovación de JWT (ID, access, refresh) con rotación del refresh token | Cognito | — |
| Emails de invitación, códigos de verificación y de recuperación | Cognito vía SES | **Plantillas de tuCasa** (trigger *Custom Message*) |
| Rol de plataforma `SUPER_ADMIN` | Cognito (grupo `super-admin`) | — |
| Membresías por conjunto (ADMIN, GUARD, RESIDENT) y unidades | Base de datos de tuCasa | tuCasa |
| Consentimiento de Habeas Data | Base de datos de tuCasa | tuCasa |

**Por qué los roles por conjunto no van en Cognito:** un mismo usuario puede ser ADMIN de un conjunto y RESIDENT de otro, con una o varias unidades. Eso no cabe en grupos planos de Cognito. Además, si se guardara en el token, al quitarle un rol a alguien seguiría vigente hasta que el token expire.

#### Cómo se conecta el frontend con Cognito

- Angular habla **directamente con la API de Cognito** usando el módulo `aws-amplify/auth` (solo la librería de autenticación, sin componentes visuales de Amplify): `signIn`, `confirmSignIn`, `resetPassword`, `confirmResetPassword`, `updatePassword`, `setUpTOTP`, `verifyTOTPSetup`, `updateMFAPreference`, `updateUserAttribute`, `confirmUserAttribute`, `fetchAuthSession`, `signOut`.
- El login usa **SRP** (*Secure Remote Password*): la contraseña nunca viaja ni pasa por el backend de tuCasa.
- El backend de FastAPI **nunca recibe contraseñas**. Solo valida JWT y ejecuta las operaciones administrativas de Cognito (invitar, deshabilitar, restablecer).

#### Configuración del User Pool

Plan **Essentials**. La *threat protection* del plan Plus (credenciales filtradas, autenticación adaptativa) queda para después del MVP.

- El email es el nombre de usuario. **Auto-registro deshabilitado:** solo entran usuarios invitados por un ADMIN o por el SUPER_ADMIN.
- **Sin dominio ni Managed Login.** App client **público** (sin *client secret*) con los flujos `ALLOW_USER_SRP_AUTH` y `ALLOW_REFRESH_TOKEN_AUTH` únicamente.
- Política de contraseñas: mínimo 10 caracteres, con mayúscula, minúscula y número. Las pantallas de tuCasa validan y muestran la misma política en vivo.
- **Prevención de enumeración de usuarios activada:** login y recuperación responden igual exista o no el correo. Las pantallas muestran mensajes genéricos ("Si el correo está registrado, te enviamos un código").
- Recuperación solo por **email verificado**.
- MFA: TOTP. Obligatorio para ADMIN y SUPER_ADMIN (si no lo tienen configurado, el login los lleva a la pantalla de configuración), opcional para residentes y guardas.
- Duración de tokens: access e ID de 60 minutos y refresh de 30 días con rotación. Las tablets de portería usan una sesión por guarda.
- **Tokens en `localStorage`** (almacenamiento por defecto de Amplify): la sesión sobrevive al cerrar el navegador, lo que evita que las tablets de portería pierdan la sesión. Para mitigar el riesgo de XSS: política **CSP estricta** (sin `unsafe-inline` ni `unsafe-eval` en scripts, `connect-src` limitado al API de tuCasa y a Cognito), sin HTML de usuario renderizado sin sanitizar (Angular sanitiza por defecto; el Markdown de comunicados se sanitiza antes de mostrarse) y access token de vida corta (60 minutos). Al cerrar sesión se ejecuta `signOut()`, que revoca el refresh token y limpia el almacenamiento.
- **Trigger *Custom Message* (Lambda)**: reemplaza los textos por defecto de AWS con plantillas HTML de tuCasa en español para la invitación, el código de recuperación y la verificación de email. Los enlaces apuntan a las pantallas de tuCasa.
- Envío de correos por **SES** con dominio propio. El correo integrado de Cognito tiene un límite diario muy bajo y no sirve en producción.

#### Pantallas de identidad que construye tuCasa

| Ruta | Pantalla | Funcionalidad de Cognito que habilita |
|---|---|---|
| `/auth/login` | Inicio de sesión (email y contraseña) | `signIn` con SRP. Según el reto que devuelva Cognito, redirige a la siguiente pantalla |
| `/auth/nueva-contrasena` | Primer ingreso: definir contraseña | Reto `NEW_PASSWORD_REQUIRED` (llega desde el email de invitación con contraseña temporal) |
| `/auth/configurar-mfa` | Activar app autenticadora: QR + código de 6 dígitos | Reto `MFA_SETUP` / `setUpTOTP` + `verifyTOTPSetup` |
| `/auth/verificar-mfa` | Ingresar código de la app autenticadora | Reto `SOFTWARE_TOKEN_MFA` |
| `/auth/recuperar` | "¿Olvidaste tu contraseña?": pedir el correo | `resetPassword` (Cognito envía el código) |
| `/auth/recuperar/confirmar` | Código recibido + nueva contraseña | `confirmResetPassword` |
| `/auth/invitacion-vencida` | La contraseña temporal expiró | Indica pedir al administrador que reenvíe la invitación |
| `/habeas-data` | Aceptación de la política de tratamiento de datos | (tuCasa) |
| `/sin-acceso` | El usuario no tiene membresías activas | (tuCasa) |
| `/cuenta/seguridad` | Mi cuenta → Seguridad | `updatePassword` (cambiar contraseña), activar/desactivar MFA (`updateMFAPreference`), "Cerrar sesión en todos los dispositivos" (`signOut({ global: true })`) |
| `/cuenta/perfil` | Mi cuenta → Perfil | Datos personales (tuCasa) y cambio de email con código (`updateUserAttribute` + `confirmUserAttribute`) |

**Pantallas administrativas de usuarios** (ADMIN en su conjunto, SUPER_ADMIN para los admins de cada conjunto). Se ejecutan en el backend con permisos IAM:

| Acción | Operación de Cognito |
|---|---|
| Invitar usuario | `AdminCreateUser` (envía la plantilla de invitación de tuCasa) |
| Reenviar invitación | `AdminCreateUser` con `MessageAction=RESEND` |
| Forzar restablecimiento de contraseña | `AdminResetUserPassword` |
| Restablecer MFA (perdió el celular) | `AdminSetUserMFAPreference` (lo desactiva para que vuelva a configurarlo en el siguiente ingreso) |
| Desactivar / reactivar usuario | `AdminDisableUser` / `AdminEnableUser` + `AdminUserGlobalSignOut` |
| Ver estado de la cuenta | `AdminGetUser` (pendiente de primer ingreso, activa, deshabilitada, MFA activo) |

#### Flujo de inicio de sesión

```
/auth/login ──signIn (SRP)──▶ Cognito
   ├─ NEW_PASSWORD_REQUIRED ──▶ /auth/nueva-contrasena ──confirmSignIn──┐
   ├─ MFA_SETUP ──────────────▶ /auth/configurar-mfa ───confirmSignIn──┤
   ├─ SOFTWARE_TOKEN_MFA ─────▶ /auth/verificar-mfa ────confirmSignIn──┤
   └─ DONE ◀────────────────────────────────────────────────────────────┘
        └─▶ tokens (access, ID, refresh) ──▶ GET /api/v1/me
              ├─ sin Habeas Data ──▶ /habeas-data
              ├─ sin membresías ───▶ /sin-acceso
              └─ OK ──▶ selector de conjunto ──▶ /admin | /porteria | /residente

Cada petición: Authorization: Bearer <access token> + X-Conjunto-Id ──▶ FastAPI
FastAPI: valida firma (JWKS), iss, client_id, token_use = access y exp
       → busca User por cognito_sub → valida Membership en el conjunto → ejecuta
```

#### Flujo de invitación

1. El ADMIN registra al residente o guarda (nombre, email, unidad, rol) en tuCasa.
2. El backend llama a `AdminCreateUser`. Cognito envía, con la plantilla de tuCasa, el email de bienvenida con una contraseña temporal y el enlace a `/auth/login`.
3. El backend guarda `User.cognito_sub` y crea la `Membership`.
4. En el primer ingreso, la pantalla `/auth/nueva-contrasena` obliga a definir la contraseña; los ADMIN pasan además por `/auth/configurar-mfa`. Luego tuCasa pide aceptar Habeas Data.
5. Si el email ya existe en Cognito (por ejemplo, porque la persona vive en otro conjunto), solo se crea la nueva `Membership` y se le notifica.

Desactivar a un residente quita su `Membership` en tuCasa. Si ya no tiene ninguna membresía activa, el backend también deshabilita el usuario en Cognito (`AdminDisableUser`) y revoca sus sesiones (`AdminUserGlobalSignOut`).

### 4.2 Roles

Un usuario puede tener roles distintos en conjuntos distintos. El rol se resuelve por **membresía** (`Membership`) y nunca solo por usuario.

| Rol | Código | Permisos principales | Restricciones |
|---|---|---|---|
| Super Admin | `SUPER_ADMIN` | Crear conjuntos, gestionar suscripciones SaaS, ver métricas globales | Rol de plataforma: grupo `super-admin` de Cognito (claim `cognito:groups`), con MFA obligatorio |
| Administrador PH | `ADMIN` | CRUD de unidades, residentes, cartera, comunicados, zonas comunes, PQRS, documentos y reportes | Solo sobre sus conjuntos |
| Consejo de administración | `CONSEJO` | Consultar reportes financieros, recaudo y conciliaciones; **aprobar por unanimidad todo cambio de configuración**; recibir el informe mensual de recaudo | Debe ser propietario. Solo lectura en lo operativo. Lo designa el SUPER_ADMIN con el acta de nombramiento, **no el ADMIN** |
| Propietario auditor | `AUDITOR` | Lectura completa de la información financiera y de control (cartera, pagos, conciliaciones, egresos y soportes, caja, exoneraciones, configuración e historial); registrar **hallazgos** que la administración debe responder | Debe ser propietario inscrito en la lista de disponibilidad. **El sistema lo asigna por sorteo cada mes**, rotando entre los inscritos; nadie lo elige a dedo. Solo lectura. Acepta un compromiso de confidencialidad y cada consulta de datos de unidades queda registrada |
| Revisor fiscal | `REVISOR_FISCAL` | Los mismos permisos de lectura y hallazgos del auditor | Persona externa (contador público). La designa la asamblea y la registra el SUPER_ADMIN con el acta, igual que al consejo. Obligatorio en conjuntos comerciales o mixtos y opcional en los residenciales. No entra al sorteo de auditores |
| Guarda / Portería | `GUARD` | Visitantes, validación de QR, correspondencia y domicilios, minuta | **Sin información financiera**, sin teléfonos completos |
| Residente | `RESIDENT` | Según su tipo (sección 6.16): **propietario** (residente o no), **arrendatario** o **familiar**. Estado de cuenta, pagos, visitas, parqueadero, reservas, PQRS e informes de transparencia (propietarios) | Solo datos de **su** unidad |

### 4.3 Matriz de permisos por recurso

"Ocupante" significa propietario que reside en la unidad, arrendatario o familiar.

| Recurso | ADMIN | CONSEJO | AUDITOR | GUARD | Propietario | Arrendatario |
|---|---|---|---|---|---|---|
| Unidades y ocupantes | CRUD | Lectura | Lectura | Lectura limitada (torre, número, nombres autorizados) | Su unidad: ver ocupantes, invitar arrendatarios y familiares, terminar un arriendo | Su unidad: invitar familiares de su hogar |
| Vehículos y mascotas | CRUD | — | — | Lectura (placa, tipo) | CRUD de su unidad | CRUD de su unidad |
| Visitas (QR) y accesos | Lectura | — | — | Validar y registrar | Si reside en la unidad | Sí |
| Correspondencia | Lectura | — | — | Crear y entregar | Si reside en la unidad | Sí |
| Minuta | Lectura | Lectura | Lectura | Crear y leer | — | — |
| Mi parqueadero (préstamo, "voy llegando") | Configura | — | — | Opera | Si reside en la unidad | Sí |
| Cuentas de cobro y pagos de su unidad | — | — | — | — | Todo el historial, pagar | Desde el inicio de su arriendo, pagar |
| Cartera y pagos de todas las unidades | CRUD, aprobar o rechazar | Lectura y reportes | Lectura detallada | — | — | — |
| Recaudo, conciliación, caja y exoneraciones | CRUD | Lectura | Lectura | Su propio turno de caja | — | — |
| Egresos y soportes | Registrar y pagar los aprobados | **Aprobar** (mayoría, o unanimidad sobre el umbral) | Lectura | — | Resumen en los informes | — |
| Configuración del conjunto | Proponer cambios | **Aprobar (unanimidad)** | Lectura | — | Ver canales de pago aprobados | Ver canales de pago aprobados |
| Historial de configuración y auditoría | Lectura | Lectura | Lectura | — | — | — |
| Hallazgos de auditoría | Responder | Lectura y responder | Crear y hacer seguimiento | — | Ver los publicados | — |
| Informes de transparencia | Publicación automática | Lectura | Lectura | — | Lectura | **Nunca** |
| Comunicados | CRUD | Lectura | Lectura | Lectura | Lectura | Lectura |
| PQRS | Gestionar y responder | Lectura | Estadísticas | — | Crear y responder las propias | Crear y responder las propias |
| Zonas comunes y reservas | Configurar y aprobar reservas | Lectura | — | Lectura del día | Reservar si reside | Reservar |
| Documentos PH | CRUD | Lectura | Lectura | — | Lectura | Lectura de los marcados para residentes (no estados financieros) |

El `REVISOR_FISCAL` tiene en esta matriz los mismos permisos que el `AUDITOR`, más la descarga de la exportación contable.

### 4.4 Estrategia de aislamiento

1. **El backend es la única autoridad.** Los *guards* de rutas en Angular solo mejoran la experiencia; la seguridad real vive en FastAPI.
2. **Identidad:** la dependencia `get_current_user()` valida el access token de Cognito y resuelve el `User` por `cognito_sub`.
3. **Contexto de tenant por petición:** el frontend envía el conjunto activo en el encabezado `X-Conjunto-Id`. La dependencia `get_tenant_context()` valida que el usuario tenga una membresía activa en ese conjunto y devuelve `TenantContext(user, conjunto_id, rol, unidad_ids)`. Las membresías se leen de la base de datos en cada petición, así que un rol retirado deja de valer de inmediato.
4. **Autorización declarativa:** cada endpoint declara `Depends(require_roles("ADMIN", ...))`. Los endpoints de plataforma exigen el grupo `super-admin` en el token.
5. **Filtro por conjunto obligatorio:** todo método de un repositorio de datos *tenant-scoped* recibe el `conjunto_id` como parámetro y lo usa en el `WHERE`; no existe un método que consulte esas tablas sin él. Las consultas de residente filtran además por sus `unidad_ids`. Las llaves foráneas compuestas `(id, conjunto_id)` impiden en la base de datos ligar registros de conjuntos distintos.
6. **Defensa en profundidad (opcional en el MVP):** políticas RLS de PostgreSQL con `SET LOCAL app.conjunto_id` por transacción.

---

## 5. Modelo de datos

Se implementa **sin ORM**: las tablas se definen en migraciones SQL (`backend/migrations/`) y las entidades del dominio son *dataclasses* en `backend/app/domain/`. **Cada fase agrega la migración de sus tablas**; la Fase 1 crea el núcleo (usuarios, políticas de datos y aceptaciones, conjuntos, unidades, membresías, auditoría y consecutivos). Todas las tablas transaccionales llevan `conjunto_id` con índice. Montos en `NUMERIC(14,2)` (pesos colombianos; `Decimal` en Python, nunca `float`), coeficientes en `NUMERIC(7,4)` y todos los `id` en UUID. Nombres de tablas y columnas en `snake_case`.

### 5.1 Núcleo multi-tenant y copropiedad

| Entidad | Campos clave |
|---|---|
| **Conjunto** | `nombre`, `etapa` (CONFIGURACION_INICIAL, EN_OPERACION), `nit`, `direccion`, `ciudad`, `telefono`, `email_administracion`, `dia_limite_pago`, `minutos_espera_aprobacion` (por defecto 3), `meses_retencion_visitantes` (por defecto 12), `modalidad_parqueadero` (PRIVADO, COMUNAL, MIXTO, SIN_PARQUEADERO), `horas_max_visitante` (por defecto 4), `permite_prestamo_parqueadero`, `minutos_vigencia_aviso_llegada` (por defecto 30), `logo_url`, `activo` |
| **TasaMora** | `conjunto_id`, `tasa_mensual`, `vigente_desde`, `registrada_por_id`. Historial de la tasa de mora de cada conjunto; el cálculo usa la tasa vigente en cada mes |
| **Unidad** | `conjunto_id`, `torre_bloque`, `numero`, `tipo` (APARTAMENTO, CASA, LOCAL, PARQUEADERO), `coeficiente`, `referencia_pago` (numérica, fija y única en el conjunto; identifica la unidad en el recaudo bancario), `estado_cartera` (AL_DIA, EN_MORA), `activa`. Única por `(conjunto_id, torre_bloque, numero)` |
| **User** | `cognito_sub` (único, vínculo con Cognito), `email` (único, copia sincronizada), `telefono`, `nombre_completo`, `documento_identidad`, `activo`. **Sin contraseña:** la gestiona Cognito |
| **PoliticaDatos** | `version` (única), `texto`, `vigente_desde`, `publicada_por_id`. La publica el SUPER_ADMIN; no se edita, se publica una versión nueva |
| **AceptacionPolitica** | `usuario_id`, `politica_id`, `aceptada_en`, `ip`, `user_agent`. Única por usuario y versión: queda la evidencia de cada aceptación |
| **Membership** | `user_id`, `conjunto_id`, `unidad_id?`, `rol` (ADMIN, CONSEJO, AUDITOR, REVISOR_FISCAL, GUARD, RESIDENT), `tipo_residente?` (PROPIETARIO, ARRENDATARIO, FAMILIAR), `reside_en_unidad` (para propietarios), `hogar_de_id?` (el familiar pertenece al hogar del propietario o del arrendatario), `fecha_inicio`, `fecha_fin?` (periodo del arriendo), `acta_documento_id?` (obligatoria para CONSEJO y REVISOR_FISCAL), `turno_auditoria_id?` (la membresía AUDITOR existe solo mientras dura el turno), `acepto_confidencialidad_en?` (AUDITOR), `activo`, `invitado_por_id`, `invitado_en` |
| **Vehiculo** | `conjunto_id`, `unidad_id`, `placa`, `tipo` (CARRO, MOTO, BICICLETA), `marca_color` |
| **Mascota** | `conjunto_id`, `unidad_id`, `nombre`, `especie`, `raza`, `potencialmente_peligrosa`, `vacunas_vigentes_hasta?`, `carne_vacunas_url?`, `poliza_url?`, `poliza_vence?` (obligatoria si es potencialmente peligrosa), `activa` |

### 5.2 Portería y control de acceso

| Entidad | Campos clave |
|---|---|
| **AutorizacionVisita** | `unidad_id`, `creado_por_id`, `nombre_visitante`, `documento_visitante`, `telefono_visitante?`, `placa_vehiculo?`, `codigo_qr` (UUID único), `codigo_corto` (6 caracteres, único entre las autorizaciones vigentes del conjunto), `fecha_inicio`, `fecha_fin`, `origen` (PREVIA, EN_PORTERIA), `estado` (ESPERANDO_RESIDENTE, PENDIENTE, USADO, RECHAZADO, EXPIRADO, CANCELADO), `respondida_por_id?`, `respondida_en?` |
| **RegistroAcceso** | `unidad_id`, `guarda_id`, `autorizacion_id?`, `tipo` (VISITANTE, DOMICILIO, PROVEEDOR), `nombre_persona`, `documento`, `placa`, `metodo_validacion` (QR, CODIGO_CORTO, DOCUMENTO, BUSQUEDA_UNIDAD, APROBACION_RESIDENTE, PROTOCOLO_CONJUNTO), `documento_verificado`, `observaciones`, `hora_entrada`, `hora_salida?`, `anonimizado_en?` |
| **Correspondencia** | `unidad_id`, `guarda_id`, `tipo` (PAQUETE, SOBRE, DOMICILIO, RECIBO_PUBLICO), `remitente`, `foto_url?`, `estado` (EN_PORTERIA, ENTREGADO), `fecha_recepcion`, `fecha_entrega?`, `recibido_por_nombre?` |
| **SolicitudTrasteo** | `unidad_id`, `solicitado_por_id`, `tipo` (ENTRADA, SALIDA), `fecha`, `hora_inicio`, `hora_fin`, `placa_vehiculo`, `empresa?`, `personal` (JSONB: nombre y documento), `estado` (SOLICITADO, APROBADO, RECHAZADO, EN_CURSO, TERMINADO, CANCELADO), `aprobado_por_id?`, `motivo_rechazo?`, `observaciones_porteria?`, `novedades_danos?` |
| **LlamadaPorteria** | `conjunto_id`, `unidad_id`, `guarda_id`, `contestada_por_id?`, `inicio`, `fin?`, `estado` (TIMBRANDO, CONTESTADA, NO_CONTESTADA, RECHAZADA), `registro_acceso_id?`. Sin grabación de audio |
| **MinutaBitacora** | `guarda_id`, `categoria` (NOVEDAD, RONDA, INCIDENTE, ENTREGA_TURNO), `descripcion`, `foto_url?` |

### 5.3 Cartera y recaudo

| Entidad | Campos clave |
|---|---|
| **ConceptoCobro** | `nombre`, `tipo` (ORDINARIA, EXTRAORDINARIA, FONDO_IMPREVISTOS, MULTA, OTRO), `calculo_por_coeficiente`, `valor_base` (presupuesto mensual si es por coeficiente, valor fijo si no), `activo` |
| **CuentaCobro** | `unidad_id`, `periodo` (`YYYY-MM`), `fecha_emision`, `fecha_vencimiento`, `valor_capital`, `valor_interes_mora`, `valor_total`, `saldo_pendiente`, `estado` (PENDIENTE, PAGO_PARCIAL, PAGADA, VENCIDA). Única por `(unidad_id, periodo)` |
| **CuentaCobroItem** | `cuenta_cobro_id`, `concepto_cobro_id`, `descripcion`, `valor`. Desglose por concepto |
| **Pago** | `unidad_id`, `cuenta_cobro_id?`, `registrado_por_id`, `monto`, `canal` (WOMPI, LLAVE_BRE_B, COMPROBANTE, EFECTIVO), `metodo` (PSE, NEQUI, DAVIPLATA, TARJETA, BRE_B, TRANSFERENCIA, EFECTIVO), `referencia`, `comprobante_url?`, `estado` (PENDIENTE_PASARELA, EN_REVISION, APROBADO, RECHAZADO), `movimiento_bancario_id?`, `observacion_admin?`, `fecha_pago`, `proveedor_externo?`, `id_externo?` (único, para que el webhook sea idempotente) |
| **TasaReferencia** | `vigente_desde`, `vigente_hasta`, `interes_bancario_corriente_ea`, `tasa_usura_ea`, `tope_mensual_ph` (1,5 veces el interés bancario corriente, convertido a tasa mensual), `fuente` (resolución de la Superintendencia Financiera), `registrada_por_id`. Tabla de plataforma, común a todos los conjuntos |
| **MovimientoFondo** | `conjunto_id`, `fondo` (IMPREVISTOS), `tipo` (APORTE, USO, RENDIMIENTO, AJUSTE), `valor`, `fecha`, `cuenta_cobro_id?`, `egreso_id?`, `acta_documento_id?` (obligatoria para USO), `registrado_por_id`. El saldo del fondo es la suma de sus movimientos |
| **CertificadoCartera** | `conjunto_id`, `unidad_id`, `tipo` (PAZ_Y_SALVO, CERTIFICADO_DEUDA), `solicitado_por_id`, `fecha_corte`, `datos` (JSONB: cuentas, capital, intereses por periodo, tasa aplicada, saldo a favor), `firmado_por_id` (ADMIN), `codigo_verificacion` (único), `vigente_hasta`, `documento_id`, `anulado_en?` |
| **AplicacionPago** | `pago_id`, `cuenta_cobro_id`, `monto_interes`, `monto_capital`. Traza cómo se imputó cada pago |
| **ConfiguracionRecaudo** | `conjunto_id` (única), `version`, `wompi_habilitado`, `wompi_modo` (PRUEBAS, PRODUCCION), `wompi_llave_publica`, `wompi_secreto_ref` (referencia a Secrets Manager; las llaves privadas nunca se guardan en la base de datos), `llave_bre_b_habilitada`, `llave_bre_b` (valor), `tipo_llave` (NIT, CELULAR, CORREO, ALFANUMERICA), `banco`, `titular`, `nit_titular`, `canales_cuotas`, `canales_parqueadero`, `aprobada_en`. Solo cambia mediante una solicitud aprobada |
| **SolicitudCambioConfiguracion** | `conjunto_id`, `propuesta_por_id`, `secciones` (GENERAL, CARTERA, RECAUDO, PORTERIA, PARQUEADEROS, ZONAS_COMUNES, ADMINISTRADORES, COEFICIENTES), `cambios` (JSONB: valor anterior y nuevo de cada parámetro, con las llaves privadas enmascaradas), `motivo`, `estado` (PENDIENTE, APROBADA, RECHAZADA, CANCELADA, VENCIDA), `aprobadores_requeridos` (consejeros activos al momento de enviarla), `expira_en`, `aplicada_en?` |
| **AprobacionCambio** | `solicitud_id`, `consejero_id`, `decision` (APROBAR, RECHAZAR), `comentario`, `fecha`. Una solicitud se aplica solo cuando **todos** los consejeros requeridos aprueban |
| **MovimientoBancario** | `conjunto_id`, `fecha`, `valor`, `descripcion`, `referencia`, `origen_archivo`, `importado_por_id`, `banco`, `formato` (BANCOLOMBIA, DAVIVIENDA, GENERICO_CSV, RECAUDO_REFERENCIADO), `referencia_unidad?` (si el banco la informa), `conciliado`. Líneas del extracto bancario importado para conciliar pagos por llave Bre-B y transferencias |

### 5.4 Documentos PDF y envíos de correo

| Entidad | Campos clave |
|---|---|
| **DocumentoGenerado** | `conjunto_id`, `tipo` (CUENTA_COBRO, RECIBO_PAGO, FACTURA_SUSCRIPCION, PAZ_Y_SALVO, CERTIFICADO_DEUDA, CITACION_DESCARGOS, DECISION_SANCION, INFORME_TRANSPARENCIA), `entidad_id`, `numero` (consecutivo por conjunto y tipo), `archivo_url`, `hash_sha256`, `generado_en`. Inmutable: si hay que corregir, se genera una nueva versión y la anterior se conserva |
| **EnvioCorreo** | `conjunto_id`, `documento_id?`, `tipo`, `destinatario`, `ses_message_id`, `estado` (EN_COLA, ENVIADO, ENTREGADO, REBOTADO, QUEJA, FALLIDO), `intentos`, `enviado_en`, `actualizado_en`. Evidencia del envío y de la entrega |

### 5.5 Comunicación y PQRS

| Entidad | Campos clave |
|---|---|
| **Comunicado** | `autor_id`, `titulo`, `contenido` (Markdown), `categoria` (GENERAL, MANTENIMIENTO, SEGURIDAD, ASAMBLEA), `adjunto_url?`, `fijado` |
| **Pqrs** | `unidad_id`, `creado_por_id`, `radicado` (ej. `PQRS-2026-0042`, único por conjunto), `tipo` (PETICION, QUEJA, RECLAMO, SUGERENCIA), `asunto`, `descripcion`, `evidencia_url?`, `estado` (ABIERTO, EN_PROCESO, RESUELTO, CERRADO) |
| **PqrsMensaje** | `pqrs_id`, `autor_id`, `mensaje`, `es_respuesta_oficial` |
| **Consecutivo** | `conjunto_id`, `tipo`, `anio`, `ultimo`. Genera radicados sin colisiones bajo concurrencia (`SELECT … FOR UPDATE`) |

### 5.6 Zonas comunes

| Entidad | Campos clave |
|---|---|
| **ZonaComun** | `nombre`, `descripcion`, `capacidad`, `valor_alquiler`, `requiere_aprobacion`, `bloquear_si_en_mora`, `horario_apertura`, `horario_cierre`, `activa`, `esencial` (nunca se restringe por mora ni por sanción) |
| **ReservaZona** | `zona_comun_id`, `unidad_id`, `solicitante_id`, `fecha_reserva`, `hora_inicio`, `hora_fin`, `estado` (PENDIENTE_PAGO, CONFIRMADA, RECHAZADA, CANCELADA), `acepto_reglamento` |

### 5.7 Documentos y auditoría

| Entidad | Campos clave |
|---|---|
| **DocumentoPH** | `titulo`, `categoria` (REGLAMENTO_PH, MANUAL_CONVIVENCIA, ACTA_ASAMBLEA, ESTADOS_FINANCIEROS), `archivo_url`, `visible_para_residentes` |
| **AuditLog** | `conjunto_id`, `user_id`, `accion`, `entidad`, `entidad_id`, `datos` (JSONB). Registra la aprobación y el rechazo de pagos, los cambios de coeficientes, la generación de cartera y el alta o baja de usuarios y membresías |

### 5.8 Plataforma SaaS (suscripciones)

| Entidad | Campos clave |
|---|---|
| **PlanTarifario** | `nombre`, `vigente_desde` (única), `valor_minimo_mensual`, `descuento_pago_anual_pct`, `dias_prueba`, `dias_gracia`, `dias_pago`, `creado_por_id`. **Tarifa base general** que define el SUPER_ADMIN. Cada versión es inmutable; a un periodo le aplica la versión vigente en su primer día |
| **TramoTarifa** | `plan_tarifario_id`, `viviendas_desde`, `viviendas_hasta?`, `valor_por_vivienda`. Inmutable, como su versión |
| **DatosFacturacionPlataforma** | `razon_social`, `nit`, `direccion`, `ciudad`, `telefono?`, `email`, `instrucciones_pago`. Fila única con los datos de tuCasa que salen en la factura; los edita el SUPER_ADMIN |
| **Suscripcion** | `conjunto_id` (única), `estado` (PRUEBA, ACTIVA, EN_MORA, SUSPENDIDA, CANCELADA), `fecha_inicio`, `fin_prueba?` (último día de prueba), `periodicidad` (MENSUAL, ANUAL), `cancelada_en?`, `motivo_cancelacion?`. No guarda la versión de la tarifa: se busca por fecha al facturar |
| **CondicionNegociada** | `suscripcion_id`, `tipo` (PRECIO_POR_VIVIENDA, PRECIO_FIJO_MENSUAL, DESCUENTO_PCT, MINIMO_MENSUAL, DESCUENTO_ANUAL_PCT, DIAS_PRUEBA, DIAS_GRACIA), `valor`, `vigente_desde`, `vigente_hasta?`, `motivo`, `aprobada_por_id`. Opciones de negociación por conjunto que reemplazan el valor de la tarifa base mientras estén vigentes; dos del mismo tipo no se pueden cruzar en fechas |
| **FacturaSuscripcion** | `numero` (consecutivo global de tuCasa), `suscripcion_id`, `periodo_desde`, `periodo_hasta`, `periodicidad`, `cantidad_viviendas` (foto del momento), `valor_base`, `descuentos` (JSONB con cada paso del cálculo y si fue negociado), `valor_total`, `valor_pagado`, `fecha_emision`, `fecha_vencimiento`, `estado` (PENDIENTE, PAGADA, VENCIDA, ANULADA), `anulada_en?`, `motivo_anulacion?`. El PDF es un `DocumentoGenerado` de tipo `FACTURA_SUSCRIPCION` |
| **PagoSuscripcion** | `factura_id`, `monto`, `metodo` (TRANSFERENCIA, CONSIGNACION), `referencia`, `fecha_pago`, `registrado_por_id`. Solo se insertan |

### 5.9 Parqueaderos

| Entidad | Campos clave |
|---|---|
| **Parqueadero** | `conjunto_id`, `codigo` (ej. `S1-045`), `zona` (sótano, nivel, bloque), `tipo_vehiculo` (CARRO, MOTO, BICICLETA), `categoria` (PRIVADO, COMUNAL, VISITANTE, MOVILIDAD_REDUCIDA), `unidad_privada_id?` (si el parqueadero es una unidad privada con coeficiente propio, `Unidad.tipo = PARQUEADERO`), `fuera_de_servicio`, `activo`. Una celda física |
| **AsignacionParqueadero** | `parqueadero_id`, `unidad_id`, `vehiculo_id?`, `origen` (PROPIEDAD, ASIGNACION_ADMIN, SORTEO), `fecha_inicio`, `fecha_fin?`. Qué vivienda usa cada celda privada o comunal; conserva el historial |
| **DisponibilidadPrestamo** | `parqueadero_id`, `unidad_id`, `creada_por_id`, `desde`, `hasta`, `estado` (ACTIVA, FINALIZADA, CANCELADA). El residente ofrece su celda para visitantes mientras no la usa |
| **OcupacionParqueadero** | `conjunto_id`, `parqueadero_id`, `tipo` (RESIDENTE, VISITANTE), `unidad_id`, `registro_acceso_id?`, `placa`, `inicio`, `fin_previsto?`, `fin?`, `registrada_por_id`. La ocupación abierta (`fin` nulo) es el estado actual de la celda |
| **AvisoLlegada** | `conjunto_id`, `parqueadero_id`, `unidad_id`, `creado_por_id`, `hora_estimada`, `estado` (ACTIVO, CELDA_LIBERADA, CUMPLIDO, CANCELADO, VENCIDO), `atendido_por_id?`, `atendido_en?` |
| **SorteoParqueaderos** | `conjunto_id`, `realizado_por_id`, `fecha`, `vigencia_hasta`, `semilla`, `participantes` (JSONB), `resultado` (JSONB). Sorteo auditable de celdas comunales |
| **ConfiguracionCobroParqueadero** | `conjunto_id` (única), `cobro_activo`, `modo_inicio_cobro` (DESDE_FIN_TIEMPO_GRATIS, DESDE_INGRESO), `unidad_cobro` (HORA_O_FRACCION, FRACCION_MINUTOS, MINUTO), `minutos_fraccion?`, `metodos_permitidos` (EFECTIVO, WOMPI, LLAVE_BRE_B, CARGO_A_UNIDAD). Los datos de Wompi y de la llave están en `ConfiguracionRecaudo` |
| **TarifaParqueaderoVisitante** | `conjunto_id`, `tipo_vehiculo` (CARRO, MOTO, BICICLETA), `minutos_gratis`, `valor_hora`, `tope_diario?`, `vigente_desde`, `registrada_por_id`. Versionada: un cambio no afecta cobros ya calculados |
| **CobroParqueadero** | `conjunto_id`, `numero` (consecutivo por conjunto), `ocupacion_id`, `unidad_visitada_id`, `placa`, `tipo_vehiculo`, `entrada`, `salida`, `minutos_totales`, `minutos_gratis`, `minutos_cobrados`, `tarifa_id`, `valor_calculado`, `exoneracion?`, `motivo_exoneracion?`, `valor_final`, `estado` (PENDIENTE, PAGADO, EXONERADO, CARGADO_A_UNIDAD), `cuenta_cobro_id?` |
| **PagoParqueadero** | `cobro_id`, `metodo` (EFECTIVO, WOMPI_NEQUI, WOMPI_OTRO, LLAVE_BRE_B), `monto`, `wompi_transaccion_id?` (único), `referencia_transferencia?`, `estado` (PENDIENTE, APROBADO, POR_CONCILIAR, RECHAZADO, ANULADO), `recibido_por_id?`, `turno_caja_id?`, `fecha` |
| **TurnoCaja** | `conjunto_id`, `guarda_id`, `apertura`, `cierre?`, `efectivo_esperado`, `efectivo_entregado?`, `diferencia?`, `observaciones`, `recibido_por_id?`. Cuadre del efectivo que recibe cada guarda en su turno |

### 5.10 Transparencia y auditoría

| Entidad | Campos clave |
|---|---|
| **CategoriaEgreso** | `conjunto_id`, `nombre` (ej. Vigilancia, Aseo, Servicios públicos comunes, Mantenimiento, Honorarios, Seguros, Fondo de imprevistos), `presupuesto_anual`, `anio` |
| **Egreso** | `conjunto_id`, `fecha`, `categoria_id`, `proveedor`, `nit_proveedor`, `descripcion`, `valor`, `medio_pago`, `soporte_url` (factura o cuenta de cobro, obligatoria), `comprobante_pago_url?`, `movimiento_bancario_id?`, `registrado_por_id`, `contrato_id?`, `regla_aprobacion` (MAYORIA, UNANIMIDAD, fijada al enviarlo según el umbral vigente), `aprobadores_requeridos`, `urgente`, `motivo_urgencia?`, `estado` (BORRADOR, PENDIENTE_APROBACION, APROBADO, RECHAZADO, PAGADO, PENDIENTE_RATIFICACION, NO_RATIFICADO, ANULADO), `aprobado_en?`, `pagado_en?`, `motivo_anulacion?`. No se borra: se anula con motivo |
| **AprobacionEgreso** | `egreso_id`, `consejero_id`, `decision` (APROBAR, RECHAZAR), `comentario`, `fecha`. Un voto por consejero |
| **HallazgoAuditoria** | `conjunto_id`, `auditor_id`, `titulo`, `descripcion`, `evidencias` (JSONB con referencias a pagos, egresos o movimientos), `severidad` (OBSERVACION, ALERTA, CRITICO), `estado` (ABIERTO, RESPONDIDO, CERRADO), `fecha_limite_respuesta`, `publicado_a_propietarios` |
| **HallazgoRespuesta** | `hallazgo_id`, `autor_id`, `mensaje`, `adjuntos`, `fecha` |
| **AccesoDatosSensibles** | `conjunto_id`, `user_id`, `rol`, `recurso`, `entidad_id`, `fecha`. Registro de cada consulta de datos financieros por unidad hecha por consejeros y auditores |
| **InscripcionAuditoria** | `conjunto_id`, `user_id`, `unidad_id`, `inscrita_en`, `activa`, `retirada_en?`. Lista de propietarios disponibles para auditar |
| **TurnoAuditoria** | `conjunto_id`, `periodo` (mes), `auditor_id`, `sorteo_semilla`, `candidatos` (JSONB), `estado` (ASIGNADO, ACEPTADO, DECLINADO, EN_CURSO, CERRADO, SIN_CIERRE, REVOCADO), `acepta_antes_de`, `inicio`, `fin`, `fin_cierre` (fin más días de cierre), `informe_cierre?` (resumen del auditor: qué revisó y hallazgos), `cerrado_en?` |
| **InformeTransparencia** | `conjunto_id`, `tipo` (MENSUAL, ANUAL_ASAMBLEA), `periodo`, `datos` (JSONB con las cifras), `documento_id` (PDF), `publicado_en`, `enviado_a_propietarios` |

### 5.11 Revisión de fraude con IA

| Entidad | Campos clave |
|---|---|
| **HabilitacionIA** | `conjunto_id` (única), `habilitada`, `habilitada_por_id` (SUPER_ADMIN), `habilitada_en`, `motivo`, `limite_mensual_usd`, `frecuencia` (SEMANAL, MENSUAL), parámetros del motor (`dias_historial`, `factor_desviacion`, `pct_bajo_umbral`, `dias_proveedor_nuevo`, `min_repeticiones`, `pct_concentracion`, `dias_sin_movimiento`, `max_documentos_ia`, con valores iniciales en la tabla), `deshabilitada_en?`, `deshabilitada_por_id?`, `motivo_deshabilitacion?`. No está ligada a ningún plan ni tarifa |
| **RevisionIA** | `conjunto_id`, `periodo_desde`, `periodo_hasta`, `estado` (EN_COLA, EN_PROCESO, COMPLETADA, FALLIDA), `registros_revisados`, `documentos_leidos`, `tokens_entrada`, `tokens_salida`, `costo_estimado_usd`, `version_reglas`, `version_prompt`, `modelo`, `manual`, `solicitada_por_id?`, `limite_alcanzado`, `error?`, `intentos`, `encolada_en`, `iniciada_en`, `terminada_en`. La tabla es también la cola del worker |
| **BitacoraVigilanciaIA** | `conjunto_id`, `accion` (ACTIVADA, ACTUALIZADA, APAGADA, PAUSADA_POR_TOPE), `motivo?`, `limite_mensual_usd?`, `frecuencia?`, `mes?` y `costo_mes_usd?` (la pausa, una por mes), `registrada_por_id?` (nulo si la registra el sistema), `registrada_en`. Solo inserción |
| **SenalRiesgo** | `revision_id`, `conjunto_id`, `tipo` (ver sección 6.17), `origen` (REGLA, ESTADISTICA, IA), `severidad` (BAJA, MEDIA, ALTA), `confianza`, `explicacion`, `evidencias` (JSONB con referencias a pagos, egresos, movimientos, cobros o soportes), `numero` (consecutivo por conjunto), `estado` (NUEVA, EN_REVISION, DESCARTADA, CONVERTIDA_EN_HALLAZGO), `revisada_por_id?`, `revisada_en?`, `motivo_descarte?`, `hallazgo_id?` |

### 5.12 Convivencia, mantenimientos y pólizas

| Entidad | Campos clave |
|---|---|
| **ProcesoSancion** | `conjunto_id`, `radicado`, `unidad_id`, `conducta` (texto y artículo del reglamento o manual de convivencia que la tipifica), `origen` (PQRS, MINUTA, ADMIN), `pqrs_id?`, `estado` (ABIERTO, CITADO_A_DESCARGOS, EN_DECISION, SANCIONADO, ARCHIVADO, EN_RECURSO, EN_FIRME), `organo_decisor` (CONSEJO, ASAMBLEA, según el reglamento), `valor_multa?`, `concepto_cobro_id?`, `en_firme_en?`, `dias_restriccion?`, `restriccion_desde?`, `restriccion_hasta?` (restricción del uso de zonas comunes no esenciales, Art. 59 num. 3) |
| **ActuacionSancion** | `proceso_id`, `tipo` (APERTURA, CITACION, DESCARGOS, PRUEBA, DECISION, RECURSO, DECISION_RECURSO, ARCHIVO), `autor_id`, `texto`, `adjuntos`, `documento_id?`, `notificada_en?`, `fecha` |
| **ActivoMantenimiento** | `conjunto_id`, `nombre` (ej. Ascensor torre 1, Motobomba, Extintores, Tanque de agua), `tipo`, `ubicacion`, `requiere_certificacion` |
| **PlanMantenimiento** | `activo_id`, `actividad`, `frecuencia_dias`, `proveedor_id?`, `proxima_fecha`, `dias_alerta` |
| **EjecucionMantenimiento** | `plan_id`, `fecha`, `proveedor_id?`, `observaciones`, `soporte_url?`, `certificado_url?`, `certificado_vence?`, `egreso_id?` |
| **Proveedor** | `conjunto_id`, `nombre`, `nit`, `contacto`, `activo`. Lo usan egresos, contratos y mantenimientos |
| **RadicadoProveedor** | `conjunto_id`, `anio`, `consecutivo` (rótulo `R-AAAA-NNNN`), `proveedor_id`, `tipo` (FACTURA_ELECTRONICA, CUENTA_COBRO), `numero_documento`, `fecha_emision`, `fecha_vencimiento?`, `valor`, `iva?`, `cufe?`, `concepto`, `documento_archivo_id`, `xml_archivo_id?`, `origen` (ADMINISTRACION, PROVEEDOR), `enlace_id?`, `estado` (RADICADO, EN_EGRESO, DEVUELTO), `egreso_id?`, `motivo_devolucion?` |
| **EnlaceRadicacion** | `conjunto_id`, `proveedor_id`, `token_hash` (el token solo lo ve quien crea el enlace), `correo?`, `vence_en`, `revocado_en?`. Un enlace vigente por proveedor |
| **ContratoProveedor** | `proveedor_id`, `objeto`, `valor_mensual?`, `inicio`, `fin`, `renovacion_automatica`, `documento_url`, `dias_alerta` |
| **Poliza** | `conjunto_id`, `tipo` (AREAS_COMUNES, RESPONSABILIDAD_CIVIL, MANEJO, OTRA), `aseguradora`, `numero`, `valor_asegurado`, `inicio`, `vence`, `documento_url`, `dias_alerta` |

### 5.13 Integraciones contables

| Entidad | Campos clave |
|---|---|
| **MapeoContable** | `conjunto_id`, `origen` (CONCEPTO_COBRO, CATEGORIA_EGRESO, CANAL_RECAUDO, FONDO), `origen_id`, `cuenta_puc`, `centro_costo?`. Lo define el contador del conjunto |
| **ExportacionContable** | `conjunto_id`, `periodo`, `formato` (SIIGO, WORLD_OFFICE, HELISA, CSV_GENERICO), `generada_por_id`, `archivo_url`, `hash_sha256`, `registros`, `generada_en` |
| **FacturaElectronica** | `conjunto_id`, `origen` (COBRO_PARQUEADERO, RESERVA_ZONA, OTRO_INGRESO_GRAVADO), `origen_id`, `adquiriente` (JSONB: nombre, documento, correo; consumidor final si no lo da), `base`, `iva`, `total`, `proveedor_tecnologico`, `cufe?`, `estado` (PENDIENTE, ENVIADA, ACEPTADA, RECHAZADA), `respuesta` (JSONB), `pdf_url?` |

### 5.14 Asambleas de copropietarios

| Entidad | Campos clave |
|---|---|
| **Asamblea** | `conjunto_id`, `tipo` (ORDINARIA, EXTRAORDINARIA), `convocatoria` (PRIMERA, SEGUNDA), `modalidad` (PRESENCIAL, VIRTUAL, MIXTA), `titulo`, `orden_del_dia[]`, `fecha_hora`, `lugar?`, `enlace_reunion?` (https), `sistema_votacion` (COEFICIENTE, UNIDAD), `max_poderes?`, `asamblea_previa_id?` (la de primera convocatoria sin quórum), `estado` (CONVOCADA, EN_CURSO, CERRADA, SIN_QUORUM, CANCELADA), `iniciada_en?`, `cerrada_en?`, `motivo_cancelacion?`, `recordada_en?`, `acta_archivo_id?`, `acta_adjuntada_en?` (desde ahí corre el plazo de impugnación), `minutos_tolerancia_quorum` y `anios_retencion_poderes` (copiados del reglamento al convocar), `poderes_depurados_en?`. Una sola EN_CURSO por conjunto |
| **PoderAsamblea** | `asamblea_id`, `unidad_id`, `otorgado_por_id?` (el propietario desde la app) o `documento_archivo_id?` (poder en papel), `apoderado_usuario_id?`, `apoderado_nombre`, `apoderado_documento?` (se borra al vencer la retención), `revocado_en?`, `depurado_en?`. Un poder vigente por unidad |
| **AsistenciaAsamblea** | `asamblea_id`, `unidad_id`, `representacion` (PROPIETARIO, APODERADO), `origen` (APP, MESA), `poder_id?`, `usuario_id?` (nulo si la registró la mesa), `asistente_documento?`, `coeficiente` (copia al llegar), `llegada_en`, `retiro_en?`, `retirada_por?` (ASISTENTE, MESA, CIERRE), `motivo_retiro?`. Una asistencia abierta por unidad; las cerradas quedan como historia |
| **VotacionAsamblea** | `asamblea_id`, `orden`, `enunciado`, `opciones[]` (2 a 10), `mayoria` (SIMPLE, CALIFICADA_70), `estado` (PREPARADA, ABIERTA, CERRADA), unidades y peso presentes y total de la copropiedad al abrir y al cerrar, `sin_quorum_al_cierre`. Una ABIERTA por asamblea |
| **VotoAsamblea** | `votacion_id`, `unidad_id` (único por votación), `opcion`, `peso`, `asistencia_id`, `usuario_id?`, `registrado_por_id` (la mesa, si votó en el salón) |
| **ConfiguracionReglamento** | `conjunto_id`, `minutos_tolerancia_quorum` (0 a 120, por defecto 0), `sistema_votacion` (COEFICIENTE por defecto), `max_poderes?` (1 a 100; nulo: sin límite), `anios_retencion_poderes` (1 a 20, por defecto 10). Una fila por conjunto (sección «Reglamento» de la configuración); cada asamblea copia la tolerancia y la retención al convocarse |

### 5.15 Comercio vecinal y domicilios

| Entidad | Campos clave |
|---|---|
| **Conjunto** (campos nuevos) | `latitud?`, `longitud?`, `emprendimientos_habilitados` (falso por defecto), `reportes_para_pausar` (por defecto 3), `tiendas_habilitadas` (verdadero por defecto; Fase 20). La ubicación la registra el SUPER_ADMIN; sin ella el conjunto no ve tiendas cercanas |
| **CategoriaComercio** | `nombre`, `activa`. La administra el SUPER_ADMIN |
| **Tienda** | Negocio de fuera del conjunto, de nivel de plataforma: `razon_social`, `nombre_comercial`, `tipo_documento` (NIT, CEDULA), `documento`, `camara_comercio_archivo_id?`, `direccion`, `latitud`, `longitud`, `categoria_id`, `descripcion`, `horario`, `canales_contacto` (JSONB: WhatsApp, teléfono, sitio web), `logo_archivo_id?`, `verificada_por_id?` (SUPER_ADMIN), `verificada_en?`, `estado` (BORRADOR, VERIFICADA, SUSPENDIDA) |
| **PlanPublicidad** | `nombre`, `radio_km`, `valor_mensual`, `descuento_anual_pct`, `vigente_desde`, `vigente_hasta?`. Versionado como la tarifa de la suscripción: cambiarlo no altera las pautas ya pagadas |
| **PautaTienda** | `tienda_id`, `plan_id`, `periodicidad` (MENSUAL, ANUAL), `desde`, `hasta`, `valor`, `estado` (PENDIENTE_PAGO, ACTIVA, VENCIDA, SUSPENDIDA), `pagada_en?`, `pago_registrado_por_id?`, `soporte_pago_archivo_id?`. Es un ingreso de la plataforma: no tiene `conjunto_id` ni toca la cartera de ningún conjunto |
| **BloqueoTienda** | `conjunto_id`, `tienda_id`, `motivo`, `solicitud_configuracion_id` (lo aprueba el consejo), `creado_en`, `levantado_en?` |
| **EstadisticaPauta** | `pauta_id`, `conjunto_id`, `fecha`, `impresiones`, `clics_contacto`. Solo conteos agregados por día; nunca quién vio o tocó |
| **PreferenciaPublicidad** | `usuario_id`, `oculta_tarjeta_inicio`. La tarjeta se oculta para ese usuario en todos sus dispositivos |
| **Emprendimiento** | `conjunto_id`, `origen` (CONJUNTO, VECINDARIO), `unidad_id?` y `usuario_id` (quien lo publica o lo postula), `nombre`, `responsable_nombre`, `categoria_id`, `descripcion`, `horario?`, `canales_contacto` (JSONB), `mostrar_unidad` (falso por defecto), `fotos[]` (hasta 5, en S3), `consentimiento_datos_en`, `declaracion_cumplimiento_en`, `estado` (PENDIENTE, PUBLICADO, RECHAZADO, PAUSADO, RETIRADO), `revisado_por_id?`, `revisado_en?`, `motivo?` |
| **ReportePublicacion** | `conjunto_id`, `tipo_publicacion` (TIENDA, EMPRENDIMIENTO), `publicacion_id`, `usuario_id`, `motivo`, `estado` (ABIERTO, ATENDIDO, DESCARTADO), `atendido_por_id?`, `respuesta?`. Un reporte abierto por usuario y publicación |
| **ProveedorDomicilios** | App de domicilios integrada (de nivel de plataforma): `nombre`, `url_eventos` (https), `secreto_ref` (nombre del secreto en Secrets Manager; el valor nunca va en la base), `estado` (ACTIVO, SUSPENDIDO), `creado_por_id` |
| **ProveedorDomiciliosConjunto** | `conjunto_id`, `proveedor_id`, `solicitud_configuracion_id` (lo aprueba el consejo), `activo` |
| **VinculacionDomicilios** | `usuario_id`, `unidad_id`, `proveedor_id`, `identificador_entrega` (opaco, generado por tuCasa), `codigo_hash?` y `codigo_vence_en?` (código de vinculación de un solo uso), `consentimiento_en`, `vinculada_en?`, `revocada_en?` |
| **DomicilioEsperado** | `unidad_id`, `origen` (INTEGRACION, MANUAL), `proveedor_id?`, `vinculacion_id?`, `referencia_pedido?`, `comercio?`, `domiciliario_nombre?`, `domiciliario_documento?`, `placa?`, `llegada_estimada?`, `vence_en`, `estado` (ESPERADO, INGRESO, SALIDA, CANCELADO, VENCIDO), `registro_acceso_id?`, `anonimizado_en?` |
| **EventoDomicilios** | `proveedor_id`, `direccion` (ENTRANTE, SALIENTE), `evento_id` (único por proveedor y dirección), `tipo`, `cuerpo` (JSONB sin datos personales del residente), `estado` (RECIBIDO, PROCESADO, RECHAZADO, PENDIENTE_ENVIO, ENVIADO, FALLIDO), `intentos`, `error?`. Es también la cola de los avisos salientes |

### Diagrama de relaciones (simplificado)

```
Conjunto 1─* Unidad 1─* (Vehiculo, Mascota, CuentaCobro, Pago, AutorizacionVisita,
   │              │        RegistroAcceso, Correspondencia, Pqrs, ReservaZona)
   │              └─* Membership *─1 User
   ├─* ConceptoCobro ─* CuentaCobroItem *─1 CuentaCobro ─* AplicacionPago *─1 Pago
   ├─* ZonaComun 1─* ReservaZona
   ├─* Comunicado, DocumentoPH, MinutaBitacora
   ├─* Pqrs 1─* PqrsMensaje
   ├─* TasaMora, DocumentoGenerado 1─* EnvioCorreo
   ├─* Parqueadero 1─* (AsignacionParqueadero, DisponibilidadPrestamo, OcupacionParqueadero, AvisoLlegada)
   ├─* CategoriaEgreso 1─* Egreso ; HallazgoAuditoria 1─* HallazgoRespuesta ; InformeTransparencia
   ├─* InscripcionAuditoria ; TurnoAuditoria
   ├─? HabilitacionIA ; RevisionIA 1─* SenalRiesgo
   ├─* ProcesoSancion 1─* ActuacionSancion ; SolicitudTrasteo ; CertificadoCartera ; MovimientoFondo
   ├─* Proveedor 1─* (ContratoProveedor, EjecucionMantenimiento) ; ActivoMantenimiento 1─* PlanMantenimiento ; Poliza
   ├─* MapeoContable ; ExportacionContable ; FacturaElectronica
   ├─* Asamblea 1─* (PoderAsamblea, AsistenciaAsamblea, VotacionAsamblea 1─* VotoAsamblea)
   ├─* Emprendimiento ; ReportePublicacion ; BloqueoTienda ; ProveedorDomiciliosConjunto
   └─1 Suscripcion 1─* (CondicionNegociada, FacturaSuscripcion 1─* PagoSuscripcion)
       PlanTarifario 1─* TramoTarifa ; PlanTarifario 1─* Suscripcion
   Tienda 1─* PautaTienda *─1 PlanPublicidad ; PautaTienda 1─* EstadisticaPauta
   ProveedorDomicilios 1─* VinculacionDomicilios 1─* DomicilioEsperado (Unidad) ; EventoDomicilios
```

---

## 6. Reglas de negocio

Toda esta lógica vive en la capa de servicios del backend (`backend/app/services/`).

### 6.1 Expensas comunes por coeficiente (Art. 25, Ley 675)

- Si el concepto es por coeficiente: `valor_unidad = valor_base × (coeficiente / 100)`.
- **Redondeo sin pérdidas:** se redondea a pesos enteros con el *método del mayor residuo*. La suma de las cuotas debe ser **exactamente** igual al presupuesto.
- **Validación:** la suma de coeficientes de las unidades activas debe ser `100.0000`. Si no lo es, el panel del admin muestra una alerta con el desfase y se bloquea la generación de cartera por coeficiente hasta corregirlo (con opción de forzarla, que queda registrada en `AuditLog`).

### 6.2 Facturación mensual

- La acción **"Generar facturación del mes"** (manual o por `POST /api/v1/cron/generar-cartera`) crea una `CuentaCobro` por unidad activa con un `CuentaCobroItem` por concepto activo.
- **Idempotente:** la restricción única `(unidad_id, periodo)` impide duplicar cuentas.
- `fecha_vencimiento` se calcula a partir de `Conjunto.dia_limite_pago`.
- **Fondo de imprevistos (Art. 35 Ley 675):** el conjunto tiene un concepto `FONDO_IMPREVISTOS` por coeficiente, con un porcentaje del presupuesto de gastos que **no puede ser menor al 1 %** (la configuración no acepta un valor menor). Cada facturación registra el aporte como `MovimientoFondo`. Usar el fondo exige el acta que lo autoriza y un egreso con soporte. Su saldo aparece separado en los informes y en el panel del consejo.

### 6.3 Mora e intereses

- Una unidad pasa a `EN_MORA` si tiene al menos una `CuentaCobro` con `fecha_vencimiento < hoy` y `saldo_pendiente > 0`. En caso contrario queda `AL_DIA`.
- El `estado_cartera` se recalcula al aprobar pagos, al generar facturación y en un cron diario.
- El interés de mora se calcula sobre el **capital vencido**, sin cobrar intereses sobre intereses.
- **La tasa es parametrizable por conjunto:** el ADMIN la registra en la configuración de su conjunto con una fecha de vigencia (`TasaMora`). Cada mes se aplica la tasa vigente en ese mes, de modo que cambiar la tasa no altera los intereses ya causados.
- **Tope legal automático (Art. 30 Ley 675):** la tasa no puede superar 1,5 veces el interés bancario corriente que certifica la Superintendencia Financiera (`TasaReferencia`), ni la tasa de usura.
  - Cada mes, un cron carga la tasa certificada; si no logra leerla de la fuente oficial, avisa al SUPER_ADMIN para que la registre a mano. Sin tasa de referencia vigente no se liquidan intereses de mora ese mes.
  - Al proponer una tasa, la configuración rechaza valores por encima del tope vigente.
  - Si el tope baja y la tasa del conjunto queda por encima, **se liquida con el tope** (nunca con la tasa del conjunto), y se avisa al ADMIN y al consejo para que ajusten la configuración.
  - El cálculo guarda en cada cuenta de cobro la tasa aplicada y la tasa de referencia del mes, para que el certificado de deuda las muestre.

### 6.4 Pagos e imputación

1. Un comprobante subido por el residente crea un `Pago` en `EN_REVISION`. **No descuenta saldo.**
2. Cuando el ADMIN lo **aprueba**, en una sola transacción atómica:
   - se imputa el monto a las cuentas con saldo, **de la más antigua a la más reciente**;
   - dentro de cada cuenta se abona **primero a intereses y luego a capital** (Art. 1653 del Código Civil);
   - se registran filas en `AplicacionPago` y se actualizan `saldo_pendiente` y el `estado` de cada cuenta;
   - un excedente queda como **saldo a favor** de la unidad;
   - se recalcula `Unidad.estado_cartera` y se escribe en `AuditLog`.
3. Si lo **rechaza**, `observacion_admin` es obligatoria y se notifica al residente.
4. El webhook de pasarela (`POST /api/v1/webhooks/wompi/{conjunto_id}`, el mismo del cobro de parqueadero) valida la firma, es idempotente por `id_externo` y crea pagos ya `APROBADO`, que pasan por la misma rutina de imputación.

#### Canales de pago de cuotas para el residente

Cada conjunto habilita uno o varios canales (sección 6.12). En "Pagos", el residente elige pagar una cuenta o todo su saldo pendiente con:

| Canal | Cómo paga el residente | Cómo se confirma |
|---|---|---|
| **Wompi** | Checkout de Wompi con los métodos que tenga el conjunto (Nequi, PSE, tarjeta, Bre-B, etc.). La referencia identifica la unidad y la cuenta | Automático por webhook: el pago se aprueba, se imputa y se envía el recibo PDF sin intervención del admin |
| **Llave Bre-B del conjunto** | La app muestra la llave aprobada del conjunto (y su QR), el titular y el banco. El residente transfiere desde su banco poniendo como descripción el código de su unidad, y registra el pago con la referencia | `EN_REVISION` hasta que se **concilia contra el extracto bancario** importado (coincidencia de valor, fecha y referencia). Con coincidencia exacta, la aprobación es en un clic |
| **Comprobante** | Transferencia o consignación tradicional, subiendo el soporte | Revisión del admin, idealmente también contra el extracto |

- La llave Bre-B lleva el dinero **directo a la cuenta bancaria del conjunto**, que suele exigir firma del consejo para retiros. Por eso es el canal preferido cuando el conjunto no quiere tener saldo en una cuenta de pasarela.
- **Recaudo referenciado:** cada unidad tiene una `referencia_pago` fija. Si el conjunto tiene un convenio de recaudo con su banco (por ejemplo, recaudo empresarial o referenciado), los pagos por PSE, corresponsal o sucursal llegan con esa referencia y se concilian **automáticamente**: valor y referencia coinciden, el pago se crea aprobado y se imputa. En transferencias por llave Bre-B, el residente escribe la referencia en la descripción.
- **Formatos de extracto:** el MVP lee los extractos y los archivos de recaudo de **Bancolombia** y **Davivienda**, más un CSV genérico con mapeo de columnas. Otros bancos se agregan después.
- **Conciliación con extracto:** el ADMIN importa el extracto del banco (CSV o Excel). El sistema propone las coincidencias con los pagos en revisión, y un pago aprobado queda ligado a su movimiento bancario. El consejo puede ver qué pagos se aprobaron **sin** movimiento bancario asociado.

### 6.5 Zonas comunes

- Si `ZonaComun.bloquear_si_en_mora` es verdadero y la unidad está `EN_MORA`, el **backend** rechaza la reserva (HTTP 409) con un mensaje claro ("Tu unidad presenta saldo vencido; ponte al día para reservar").
- La reserva se valida en el servidor: no puede cruzarse con otras reservas activas de la misma zona, debe caer dentro del horario de la zona y requiere `acepto_reglamento`.
- Si `requiere_aprobacion` o `valor_alquiler > 0`, la reserva nace en `PENDIENTE_PAGO`. En caso contrario nace `CONFIRMADA`.

### 6.6 Portería

#### Registro previo de visitas

- **Los visitantes no tienen cuenta ni inician sesión.** El residente registra la visita desde su app con el nombre y documento del visitante, el celular (opcional), la placa (opcional) y la **fecha y franja horaria** de llegada (`fecha_inicio`, `fecha_fin`).
- El sistema genera un **QR** y, debajo, un **código corto** de 6 caracteres (sin letras ni números que se confundan, como `0/O` o `1/I`). El residente los comparte desde su celular por el medio que prefiera (WhatsApp, SMS, correo) con el botón de compartir del teléfono; tuCasa no envía mensajes al visitante.
- El QR **no contiene datos personales**: solo un código aleatorio que el backend busca.

#### Validación en portería

La pantalla de portería ofrece, en este orden, las formas de encontrar la autorización:

| # | Método | Cómo funciona |
|---|---|---|
| 1 | **QR** | Se lee con la cámara de la tablet o con un lector físico USB/Bluetooth. El lector actúa como teclado y "escribe" el código en el campo de búsqueda, así que ambos funcionan sin configuración adicional |
| 2 | **Código corto** | El visitante lo dicta y el guarda lo digita |
| 3 | **Número de documento** | El guarda digita el número de la cédula física y el sistema busca autorizaciones vigentes para ese documento hoy |
| 4 | **Búsqueda por unidad** | El guarda busca torre y apartamento y ve las visitas autorizadas del día |
| 5 | **Aprobación en el momento** | Si no hay autorización, el guarda registra nombre y documento y la app envía al residente una notificación ("Juan Pérez está en portería") con **Aprobar / Rechazar**. La autorización nace con `origen = EN_PORTERIA` y estado `ESPERANDO_RESIDENTE` |
| 6 | **Llamada por la app** | Si el residente no responde la notificación, el guarda lo **llama desde la tablet**: la llamada de audio entra a la app del residente (y a la de los demás ocupantes de la unidad), que puede aprobar o rechazar durante la llamada. No se graba el audio; queda registro de la llamada (`LlamadaPorteria`) |
| 7 | **Protocolo del conjunto** | Si nadie contesta en `minutos_espera_aprobacion`, la pantalla lo indica y el guarda sigue el protocolo del conjunto (citófono, llamada telefónica). El ingreso queda registrado como `PROTOCOLO_CONJUNTO` con observaciones |

**Reglas de validación:**

- Se comprueba que la autorización exista, que pertenezca al conjunto del guarda, que esté `PENDIENTE` y que la hora actual esté dentro de `[fecha_inicio, fecha_fin]`.
- **Verificación del documento físico, siempre:** al encontrar la autorización, la pantalla muestra el nombre y el número de documento autorizados, y el guarda confirma que coinciden con la cédula que presenta el visitante (`documento_verificado`). Así un QR reenviado a otra persona no sirve.
- Si todo cuadra, la autorización pasa a `USADO` y se crea el `RegistroAcceso` con su `metodo_validacion`, en la misma transacción. El QR y el código corto no se pueden usar una segunda vez.
- Para evitar que se adivinen códigos cortos, el backend limita los intentos fallidos por guarda y por minuto.
- Las autorizaciones vencidas pasan a `EXPIRADO` (cron, o al consultarlas). Una espera en portería vencida sin respuesta sigue llevando al protocolo del conjunto.
- Quien autorizó (el residente que registró la visita o el que la aprobó en portería) debe seguir viviendo en la unidad; al terminar una membresía se cancelan las visitas vigentes y los trasteos por hacer de esa persona.
- La franja de una visita registrada por el residente no puede durar más de `horas_max_duracion_visita` (168 por defecto) ni empezar con más de `dias_max_antelacion_visita` (60 por defecto) de antelación; ambos se configuran en Portería.
- El propietario que no reside en la unidad no autoriza visitas ni ve sus visitas, su correspondencia, sus llamadas de portería ni sus trasteos.

#### Datos de los visitantes (Ley 1581)

| Dato | Tratamiento |
|---|---|
| Nombre y número de documento | Obligatorios: identificar a quien entra y dejar registro de seguridad |
| Celular | Opcional: solo para enviarle el QR o contactarlo por una novedad de su visita |
| Correo | **No se pide**: no tiene un uso en portería |
| Foto de la cédula o del rostro | **No se toma**: la imagen del rostro es un dato biométrico, que la ley trata como sensible |

- El residente declara que informó al visitante sobre el uso de sus datos, y la portería muestra un **aviso de privacidad** visible.
- **Retención:** pasados `meses_retencion_visitantes` (12 por defecto, a validar con el asesor legal del conjunto), un cron **anonimiza** nombre, documento, celular y placa de autorizaciones (también las que siguen pendientes si su franja ya salió de la retención) y registros de acceso (con sus observaciones), el personal, la placa, la empresa, las observaciones, las novedades y la foto de los trasteos, y el nombre de quien recibió la correspondencia; además purga los correos de respaldo de los avisos de visitas y correspondencia. Se conservan la fecha, la unidad y el método para las estadísticas. La minuta es de solo inserción y no se anonimiza (pendiente).
- El guarda solo ve las visitas de su conjunto, nunca el historial de un visitante en otros conjuntos.

#### Correspondencia

- Registrar correspondencia avisa al hogar que llegó un envío.
- Al entregarla, portería registra quién la recibió y el hogar recibe el aviso «Portería entregó…» con ese nombre, para que reclame si no reconoce a quien la recogió.
- Lo que sigue en portería pasados `dias_recordatorio_correspondencia` (3 por defecto, 0 = no recordar; se configura en Portería) se le recuerda al hogar en un solo aviso por unidad con todo lo que tiene en portería (basta un envío vencido), y el recordatorio se repite cada tantos días mientras no la recojan.
- El residente ve en su lista cuánto lleva cada envío en portería («llegó hoy», «hace N días»).

### 6.7 Habeas Data y privacidad (Ley 1581 de 2012)

- En el primer inicio de sesión (después del cambio de contraseña obligatorio de Cognito), el backend responde `403 HABEAS_DATA_REQUERIDO` en todos los endpoints (salvo los de aceptación y perfil) hasta que el usuario acepte explícitamente la política de tratamiento de datos. El frontend redirige a la pantalla de consentimiento. Cada aceptación queda en `AceptacionPolitica` con la versión, la fecha, la IP y el navegador. Si el SUPER_ADMIN publica una versión nueva, todos deben aceptarla de nuevo.
- El **GUARD** nunca recibe del API teléfonos completos (se enmascaran, ej. `300 *** **45`) ni saldos: los esquemas Pydantic de salida para portería excluyen esos campos. Solo ve los nombres autorizados y un botón **"Notificar por la app"** o **"Llamar por la app"**, que se ejecutan en el servidor sin exponer el número.
- Los archivos (comprobantes, evidencias) se sirven solo con URLs firmadas de corta duración.
- Cognito almacena el mínimo de datos personales (email y nombre). Teléfono, documento de identidad y demás datos de la copropiedad viven en la base de datos de tuCasa. La política de tratamiento de datos debe mencionar a AWS como encargado del tratamiento.

#### Derechos del titular (Mis datos)

Cada usuario (también el SUPER_ADMIN) tiene en **Mi cuenta → Mis datos** (`/cuenta/mis-datos`) los derechos de los arts. 8, 14 y 15 de la Ley 1581. Migración `0031_derechos_titular.sql`.

- **Copia de los datos (acceso):** `POST /me/datos/copias` encola la copia y el worker arma un ZIP con un JSON por módulo: en la raíz lo de la plataforma (perfil, consentimientos, membresías, correos y avisos recibidos, dispositivos y sus propias solicitudes) y en `conjuntos/<conjunto>/` lo de cada conjunto (unidades, vehículos, mascotas, visitas autorizadas, reservas, PQRS, cuentas de cobro, pagos, procesos de convivencia, emprendimientos, domicilios, trasteos, asistencia, votos y poderes de asambleas). Respeta la misma visibilidad que el residente tiene en pantalla: el arrendatario recibe la cartera solo desde que empezó su arriendo y el historial solo de la unidad en la que reside; nunca incluye códigos de acceso. El ZIP queda en el bucket privado bajo `titulares/<usuario>/`, se descarga con URL firmada de corta duración y se borra al vencer la retención (7 días por defecto). Una sola copia en preparación por usuario; pedirla, generarla y descargarla queda en `audit_log`.
- **Solicitudes:** CONSULTA, RECTIFICACION, SUPRESION y REVOCACION, ante un conjunto (la atiende su ADMIN en `/solicitudes-titular`) o ante tuCasa (la atiende el SUPER_ADMIN en `/plataforma/solicitudes-titular`). Radicado por conjunto y año local (`HD-AAAA-0001`; `HDP-AAAA-0001` en la plataforma). Estados RADICADA → EN_TRAMITE → RESUELTA o RECHAZADA. Plazo de **10 días hábiles** para consultas y **15** para reclamos, prorrogable una vez antes del vencimiento (**5** y **8** días hábiles) con motivo que se le comunica al titular. Los días hábiles descuentan sábados, domingos y los festivos de Colombia (Ley 51 de 1983, calculados con la Pascua en `app/domain/calendario.py`). Acuse de radicación, prórroga y respuesta llegan por correo y notificación. Los listados marcan las solicitudes por vencer o vencidas y una tarea periódica avisa a quienes atienden, una sola vez por solicitud y por aviso. La administración las atiende aunque la suscripción del conjunto esté suspendida.
- **Plazos configurables:** los días de plazo, prórroga y aviso, la retención de las copias y la vigencia de su enlace viven en `configuracion_derechos_titular` (una sola fila con los valores por defecto de la migración).
- **Rectificación:** el ADMIN corrige el dato en las pantallas existentes y cierra la solicitud con su respuesta.
- **Supresión y revocación:** la revocación equivale a una supresión. El titular sigue entrando mientras se tramita; se aplica cuando quien atiende responde que procede. Antes de responder, el detalle muestra el alcance: obligaciones que impiden suprimir todo, familiares del hogar que salen con el titular y roles vigentes. Si el titular tiene un rol distinto de residente (ADMIN, GUARD, CONSEJO…), la supresión se rechaza con `409 TITULAR_CON_ROLES` hasta que se retire por el flujo de configuración.

| Se anonimiza o elimina | Se conserva y por qué |
|---|---|
| Membresías de residente: se terminan con la misma baja de la pantalla de unidades (el hogar sale con el titular) | Historial de membresías y del registro de propietarios (Ley 675 de 2001) |
| Emprendimientos: responsable, contactos y fotos; pasan a retirados | Cuentas de cobro, pagos, recibos y certificados: soportes contables por diez años (Ley 962 de 2005, art. 28) |
| PQRS y sus mensajes: descripción y adjuntos, salvo los ligados a un proceso de convivencia | Asistencia, votos y poderes de asambleas (Ley 675, art. 47) |
| Observaciones de reservas | Procesos de convivencia y sanciones (Ley 675, arts. 59 y 60) |
| Correos en cola (se descartan) y el asunto y cuerpo de los enviados | Registros de portería y visitas hasta su anonimización por retención |
| Avisos push, suscripciones push y copias de los datos | `audit_log` y la constancia de que se enviaron correos (sin contenido) |
| Archivos en S3 (fotos, adjuntos) | La propia solicitud y su respuesta (art. 15) y las aceptaciones de la política (art. 9) |
| En la plataforma, sin obligaciones: nombre, correo, teléfono y documento de la cuenta; la cuenta se deshabilita y se borra de Cognito | Con obligaciones (propiedad vigente, saldo pendiente o proceso abierto) la supresión es **parcial**: se conservan nombre, correo y documento, se borra el teléfono y la respuesta explica qué se conserva y por qué |

### 6.8 Documentos PDF y envío por correo

Cada documento financiero se genera como **PDF**, se guarda como **evidencia** y se envía por correo:

| Documento | Cuándo se genera | Destinatarios |
|---|---|---|
| **Cuenta de cobro** | Al generar la facturación del mes | Propietarios y arrendatarios activos de la unidad (Ley 675, Art. 29: son solidarios en el pago de expensas) |
| **Informe de transparencia** | Cada mes y antes de la asamblea ordinaria | Todos los propietarios activos, el consejo y los auditores. Nunca a arrendatarios ni familiares |
| **Recibo de pago** | Cuando el ADMIN aprueba un pago (o llega aprobado por webhook) | Quien registró el pago, más propietarios y arrendatarios de la unidad |
| **Factura de suscripción** | Al generar la factura mensual de la suscripción | `email_administracion` del conjunto |

**Flujo:**

1. La acción de negocio (por ejemplo, generar la facturación) guarda los datos y publica un mensaje en **SQS** por documento. La respuesta al usuario no espera a que se generen los PDFs.
2. El **worker** genera el PDF con WeasyPrint a partir de una plantilla con el logo y los datos del conjunto, lo sube a S3, calcula su hash SHA-256 y crea el `DocumentoGenerado`.
3. El worker envía el correo por **SES** con el PDF adjunto y un enlace para verlo en tuCasa, y registra el `EnvioCorreo`.
4. SES notifica entregas, rebotes y quejas (SES → SNS → SQS) y el worker actualiza el estado del `EnvioCorreo`.
5. Si algo falla, SQS reintenta; tras 3 intentos el mensaje pasa a la cola de fallidos y se dispara una alarma.

**Evidencia:**
- Los PDFs no se sobrescriben ni se borran: el bucket tiene **versionado** y el hash permite demostrar que el documento no fue alterado.
- El ADMIN ve, por cada documento, a quién se envió, cuándo y si fue entregado o rebotó, y puede **reenviarlo**.
- El residente descarga sus cuentas de cobro y recibos desde la app en cualquier momento.

### 6.9 Suscripción del conjunto (SaaS)

- Cada conjunto residencial tiene **una suscripción**, y su valor depende de la **cantidad de viviendas**: unidades activas de tipo APARTAMENTO o CASA. Locales y parqueaderos no cuentan.
- **Todo el costo es parametrizable** desde la pantalla de plataforma del SUPER_ADMIN:
  - **Tarifa base general** (`PlanTarifario` + `TramoTarifa`): tramos de viviendas con su valor por vivienda, valor mínimo mensual, descuento por pago anual, días de prueba y días de gracia. Cambiar la tarifa base crea una nueva versión con fecha de vigencia; las facturas ya emitidas no cambian.
  - **Opciones de negociación por conjunto** (`CondicionNegociada`): precio por vivienda especial, precio fijo mensual, descuento porcentual, mínimo distinto, descuento anual distinto, más días de prueba o de gracia. Cada condición tiene vigencia, motivo y quién la aprobó, y queda en `AuditLog`.
- **Cálculo de la factura**, en este orden:
  1. Viviendas activas al momento de facturar.
  2. **Valor base:** si hay `PRECIO_FIJO_MENSUAL` negociado vigente, se usa ese valor; si hay `PRECIO_POR_VIVIENDA` negociado, viviendas × ese valor. Si no, **cobro escalonado** con los tramos de la tarifa base: las viviendas llenan los tramos en orden y cada una paga el valor del tramo en el que cae (con tramos 1–50 y 51 en adelante, un conjunto de 120 paga 50 al primer valor y 70 al segundo). Así, agregar una vivienda nunca baja la factura. La factura muestra un renglón por tramo.
  3. Se aplica el **mínimo mensual** (el negociado o el de la tarifa base).
  4. Se resta el **descuento negociado** (`DESCUENTO_PCT`), si lo hay.
  5. **Pago anual:** si la periodicidad es ANUAL, se factura una vez por año: valor mensual × 12 × (1 − descuento anual). El descuento anual es el negociado o, si no hay, el de la tarifa base.
  6. La factura guarda el detalle de cada paso en `descuentos`, y el PDF lo muestra.
- En una suscripción anual, si el conjunto agrega viviendas durante el año, la diferencia se cobra en la siguiente renovación.
- Al inicio de cada periodo, un cron genera la `FacturaSuscripcion` y el worker genera y envía el PDF.
- En el MVP el pago de la suscripción lo registra el SUPER_ADMIN manualmente (transferencia); la pasarela queda para después.
- **Estados:**
  - `PRUEBA`: periodo de prueba sin cobro.
  - `ACTIVA`: al día.
  - `EN_MORA`: factura vencida; la administración ve un aviso.
  - `SUSPENDIDA`: pasados los días de gracia (15 por defecto), la administración queda en **solo lectura**. **Portería y residentes siguen funcionando**, porque la seguridad del conjunto no se puede interrumpir.
  - `CANCELADA`: sin acceso; los datos se conservan según la política de retención.
- La factura de suscripción es un documento comercial; la factura electrónica ante la DIAN la emite tuCasa con su proveedor de facturación por fuera del sistema (fuera del alcance del MVP).

#### Página de venta

- Es una **aplicación aparte del portal** (`frontend/projects/landing`), con su propio bucket y su propia distribución de CloudFront (stack `landing`). Está pensada para el **dominio principal** (p. ej. `tucasa.com.co` y `www`); el portal sigue en su dominio. Mientras no hay dominio se sirve en `https://<id>.cloudfront.net`.
- El botón «Ingresar» lleva al portal: su URL sale del `config.json` que escribe el despliegue (`portalUrl`, salida `UrlApp` del stack `edge`).
- La distribución de la página reenvía solo `/api/v1/publico/*` a la API, sin cache: la página llama a la API en su mismo origen y no hace falta CORS.
- **No tiene precios propios.** Lee la tarifa base vigente con `GET /publico/tarifa`: tramos, valor mínimo mensual, descuento por pago anual y días de prueba. Si aún no hay tarifa vigente, no muestra precios e invita a escribir.
- La calculadora pide la cantidad de viviendas y consulta `GET /publico/tarifa/cotizacion?viviendas=N`, que usa el mismo cálculo de la factura (`liquidar`) sin condiciones negociadas. Muestra el valor mensual, el anual y el detalle por tramo.
- El contacto (nombre, ciudad, correo y teléfono) sale de los **datos de facturación de tuCasa**. Los botones abren un correo con la cotización calculada.
- Una tarifa con fecha futura se publica sola el día que entra en vigencia. Cambiar los precios de la página es registrar una nueva versión de la tarifa base en `/plataforma/tarifas`.

### 6.10 Parqueaderos

#### Modalidades (configurables por conjunto)

| Modalidad | Cómo funciona | Celdas que se pueden asignar a visitantes |
|---|---|---|
| **PRIVADO** | Cada celda pertenece a una vivienda (o es una unidad privada con coeficiente propio) | Celdas de visitantes, y las celdas privadas que su residente ofrezca mientras no las usa |
| **COMUNAL** | Las celdas son bienes comunes. La administración las asigna a viviendas, manualmente o por **sorteo** | Celdas de visitantes, y las celdas comunales libres o sin asignar, según el reglamento del conjunto |
| **MIXTO** | Combina celdas privadas y comunales | Las dos reglas anteriores, según la categoría de cada celda |
| **SIN_PARQUEADERO** | El módulo no se muestra | — |

#### Estado en tiempo real de cada celda

| Estado | Significado | Color en el mapa |
|---|---|---|
| `LIBRE` | Disponible: celda de visitantes, comunal sin uso o privada ofrecida por su residente | Verde |
| `RESERVADA` | Celda asignada a una vivienda, vacía y sin ofrecer en préstamo: portería no la asigna a visitantes (para su residente se muestra como libre) | Gris claro |
| `OCUPADA_RESIDENTE` | El vehículo de la vivienda asignada está dentro | Gris |
| `OCUPADA_VISITANTE` | Hay un visitante asignado; muestra placa, apartamento visitado y hora límite | Azul |
| `PRESTADA` | Celda de un residente ocupada temporalmente por un visitante | Morado |
| `RESIDENTE_EN_CAMINO` | El residente avisó que viene llegando; no se puede asignar a nadie más | Naranja |
| `TIEMPO_EXCEDIDO` | El visitante superó su hora límite | Rojo |
| `FUERA_DE_SERVICIO` | Celda inhabilitada por mantenimiento u otra razón | Negro |

El estado se calcula a partir de la ocupación abierta, las asignaciones, los préstamos vigentes y los avisos de llegada activos. Cada cambio se publica por SSE a las tablets de portería y a los residentes afectados.

#### Asignación temporal a visitantes

1. Cuando un visitante con vehículo es validado en portería (sección 6.6), la pantalla ofrece **"Asignar parqueadero"** con el mapa de celdas libres.
2. El sistema sugiere primero las **celdas de visitantes**; si no hay, las celdas privadas ofrecidas o las comunales libres (según la modalidad y `permite_prestamo_parqueadero`). Se respeta el tipo de vehículo y la categoría de movilidad reducida.
3. Al asignar se crea una `OcupacionParqueadero` de tipo VISITANTE, con `fin_previsto` igual al menor valor entre el fin de la autorización y `horas_max_visitante`.
4. El residente que recibe la visita ve en su app en qué celda quedó su visitante.
5. Al registrar la salida del visitante, la ocupación se cierra y la celda vuelve a `LIBRE`.
6. Si se excede la hora límite, la celda pasa a `TIEMPO_EXCEDIDO`, se alerta al guarda y se notifica al residente anfitrión.

#### Préstamo de la celda del residente

- En "Mi parqueadero", el residente puede marcar **"Mi celda está libre hasta las hh:mm"** (`DisponibilidadPrestamo`). Mientras esté vigente, portería puede asignarla a visitantes.
- En conjuntos COMUNALES, la celda asignada que esté vacía también puede usarse para visitantes si el reglamento lo permite (`permite_prestamo_parqueadero`).

#### Aviso "voy llegando"

1. El residente con celda asignada pulsa **"Voy llegando"** en la app y, opcionalmente, indica en cuántos minutos llega.
2. **Si la celda está libre:** pasa a `RESIDENTE_EN_CAMINO` y portería no puede asignarla a nadie mientras el aviso esté vigente (`minutos_vigencia_aviso_llegada`, 30 por defecto).
3. **Si la celda está ocupada por un visitante:** la tablet de portería recibe una **alerta prioritaria** con la celda, la placa del visitante y el apartamento que visita. El residente anfitrión recibe la notificación "Tu visitante debe mover su vehículo".
4. El guarda **reasigna** al visitante a otra celda libre (un toque en el mapa) o coordina su salida. Al liberar la celda, el residente que viene en camino recibe la confirmación "Tu parqueadero está libre".
5. Cuando el residente llega, el guarda marca la entrada (o el residente la confirma desde la app) y la celda pasa a `OCUPADA_RESIDENTE`. Si no llega antes del vencimiento, el aviso pasa a `VENCIDO` y la celda vuelve a estar disponible.

#### Entradas y salidas de vehículos de residentes

- Para que la ocupación sea real, cada entrada o salida de un vehículo de residente se registra: el guarda busca la placa y la marca con un toque, o el residente marca "Salí" o "Llegué" desde su app.
- La integración con cámaras de lectura automática de placas (LPR) queda para después del MVP; el modelo ya la soporta porque toda ocupación se registra por placa.

#### Sorteo de parqueaderos comunales

- El ADMIN define las celdas y la vigencia del sorteo. Desde la sección 6.33 participan **vehículos**, no viviendas: los que cada unidad inscribe, dentro del cupo por tipo, y el sistema arma la lista con reglas fijas (ver 6.33). Excluir a las unidades en mora es una regla automática que activa o desactiva el consejo.
- El sistema asigna al azar con una semilla registrada, guarda participantes y resultado en `SorteoParqueaderos` y en `AuditLog`, y notifica a cada vivienda su celda. Con la semilla, cualquiera puede repetir el sorteo y verificar que el resultado es el mismo.
- **Un sorteo no se repite hasta obtener el resultado deseado.** Una celda con una asignación vigente de un sorteo no entra en otro: para volver a sortearla, el ADMIN **anula** el sorteo vigente con un motivo obligatorio. La anulación queda en el sorteo (`anulado_en`, `anulado_por_id`, `motivo_anulacion`) y en `AuditLog` (`ANULAR_SORTEO_PARQUEADEROS`), termina las asignaciones que siguen vigentes (no si la celda está ocupada) y avisa a las viviendas afectadas. El sorteo anulado sigue publicado y verificable.
- **Doble clic:** las celdas se bloquean siempre en el mismo orden; si llegan dos sorteos iguales a la vez, el segundo espera al primero y lo rechaza la regla anterior (`SORTEO_VIGENTE`). No hace falta una llave de idempotencia.
- **Compromiso previo (commit-reveal):** el sorteo va en dos pasos. Primero el ADMIN **publica el compromiso**: el sistema genera una semilla secreta con `secrets` y publica `SHA-256(semilla + "\n" + lista canónica)`; la lista canónica son las líneas `vivienda:<id>` ordenadas y luego `celda:<id>` en el orden del algoritmo (en el sorteo por vehículo, `vehiculo:<id>:<unidad>:<tipo>` y `celda:<id>:<tipo>`, sección 6.33). Las viviendas reciben el hash por notificación. Después el ADMIN **realiza el sorteo** con esa misma semilla, que queda revelada: cualquiera recalcula el hash y repite el sorteo (la pantalla muestra «Verificado» si coinciden). Solo hay un compromiso publicado por conjunto (`409 COMPROMISO_VIGENTE`) y su lista no cambia (un disparador en `compromisos_sorteo_parqueaderos` lo impide); para cambiarla se **anula** con motivo, lo que también revela la semilla, queda en `AuditLog` y permite publicar otro. Los compromisos anulados siguen publicados.

#### Privacidad

- El guarda ve la placa, la celda y el apartamento, pero nunca el teléfono del residente ni del visitante. Las notificaciones salen del servidor.
- Las ocupaciones de visitantes se anonimizan con el mismo plazo que los demás datos de visitantes (sección 6.6).

### 6.11 Cobro de parqueadero de visitantes

#### Lo que define cada conjunto

| Parámetro | Ejemplo | Descripción |
|---|---|---|
| Cobro activo | Sí | Un conjunto puede no cobrar |
| Minutos gratis | 120 | Tiempo libre del visitante, por tipo de vehículo |
| Inicio del cobro | Desde el fin del tiempo gratis | `DESDE_FIN_TIEMPO_GRATIS`: se cobra solo el tiempo que excede lo gratis. `DESDE_INGRESO`: si se excede el tiempo gratis, se cobra todo desde la llegada |
| Valor de la hora | $3.000 carro, $1.500 moto | Por tipo de vehículo |
| Unidad de cobro | Hora o fracción | Hora o fracción, fracciones de N minutos (proporcional) o por minuto |
| Tope diario | $25.000 | Opcional |
| Métodos de pago | Efectivo, Wompi | Efectivo en portería, pago en línea con Wompi y, opcionalmente, cargo a la cuenta de cobro de la unidad visitada |

Las tarifas tienen fecha de vigencia: cambiarlas no altera cobros ya calculados.

#### Cálculo

1. `minutos_totales` = salida − entrada de la ocupación de la celda (hora del servidor).
2. Si `minutos_totales ≤ minutos_gratis`, el valor es $0 y el cobro queda en estado PAGADO, con valor cero, para dejar registro.
3. Si no:
   - `DESDE_FIN_TIEMPO_GRATIS`: minutos cobrables = `minutos_totales − minutos_gratis`.
   - `DESDE_INGRESO`: minutos cobrables = `minutos_totales`.
4. Se redondea según la unidad de cobro (por ejemplo, 1 h 10 min con "hora o fracción" = 2 horas), se multiplica por el valor de la hora y se aplica el tope diario si existe.
5. Mientras el vehículo está adentro, la tablet muestra en cada celda el **tiempo transcurrido y el valor acumulado**, y avisa cuando está por terminar el tiempo gratis.

#### Pago a la salida

1. Al registrar la salida del visitante, portería ve el valor a pagar. **No se puede cerrar la salida con saldo pendiente** sin registrar un pago, un cargo a la unidad o una exoneración.
2. Formas de pago:
   - **Nequi (Wompi):** el guarda digita el celular del visitante (o usa el que registró el residente), y el visitante recibe la solicitud de pago en su app Nequi y la aprueba.
   - **Llave Bre-B u otros métodos (Wompi):** la tablet muestra un **QR con el enlace de pago de Wompi**; el visitante lo escanea y paga desde su celular. La disponibilidad de cada método depende de lo que el conjunto tenga habilitado en su cuenta Wompi.
   - **Efectivo:** el guarda lo registra y queda sumado a su turno de caja.
   - **Cargo a la unidad** (si el conjunto lo permite): el valor se agrega a la siguiente cuenta de cobro de la unidad visitada y se notifica al residente.
3. El residente anfitrión también puede pagar desde su app el parqueadero de su visitante, antes de que salga. Si el visitante todavía está dentro del tiempo gratis, no se crea cobro (no hay nada que pagar). Lo que el anfitrión paga cubre el tiempo liquidado hasta ese momento: cuando el guarda registra la salida, el sistema liquida hasta la hora real y, si el valor supera lo pagado, cobra la diferencia en un **cobro complementario** (con su consecutivo y su comprobante) que apunta al cobro original. El cobro original no se modifica, así su pago, su factura y su asiento siguen siendo válidos. Un cobro exonerado antes de la salida no genera complemento. Mientras el visitante siga adentro, el pago del anfitrión no impide que portería lo cambie de celda.
4. **Confirmación de Wompi:** Wompi avisa el resultado al webhook `POST /api/v1/webhooks/wompi/{conjunto_id}`. El backend verifica la firma del evento con el secreto de ese conjunto, consulta la transacción a Wompi para confirmarla, registra el pago (sin duplicarlo si el aviso llega dos veces) y la tablet se actualiza en tiempo real: **"Pagado"**. Si el webhook se retrasa, la tablet puede consultar el estado directamente.
5. **Exoneración:** solo el ADMIN, o el guarda si el conjunto lo autoriza, puede exonerar un cobro, con motivo obligatorio y registro en `AuditLog` (con el consecutivo del cobro, sin la placa).
6. **Un solo pago en curso por cobro:** antes de crear otro pago (QR, Nequi) o de saldar el cobro (efectivo, llave, cargo a la unidad, exoneración), los pagos pendientes del cobro se anulan; "Usar otro método" en la tablet anula el pago en el servidor. Si Wompi aprueba después un pago anulado, se reactiva cuando el cobro sigue pendiente (con registro `PAGO_PARQUEADERO_REACTIVADO`); si el cobro ya estaba saldado, queda `PAGO_DUPLICADO_PARQUEADERO` en `AuditLog` y la administración recibe un aviso para reembolsarlo desde el panel de Wompi.
7. **Bandeja de pagos duplicados:** cada pago duplicado (cobro ya saldado o con otro valor) entra una sola vez a `pagos_parqueadero_duplicados` y aparece en la pestaña «Pagos duplicados» de Administración de parqueaderos (los órganos de control la ven en solo lectura). El ADMIN lo resuelve por fuera y registra el cierre: resolución (devuelto, abonado a otra obligación de la unidad u otra), motivo obligatorio y fecha (no futura). El cierre queda en `AuditLog` con antes y después (`CERRAR_PAGO_DUPLICADO_PARQUEADERO`) y es definitivo: no se reabre ni se cierra dos veces (`409 DUPLICADO_CERRADO`, y un disparador lo garantiza en la base). La migración `0035` trae a la bandeja los duplicados ya registrados en `AuditLog`.
7. **Nequi sin respuesta:** el pago `PENDIENTE` se guarda antes de pedirle el cobro a Wompi. Si Wompi no responde a tiempo pero la solicitud llegó al celular, el pago queda registrado con su referencia y lo resuelve el webhook, la consulta de la tablet o la conciliación periódica. Un evento aprobado con una referencia que ningún pago reconoce queda en `AuditLog` (`PAGO_WOMPI_REFERENCIA_DESCONOCIDA`).
8. El visitante recibe un comprobante digital: un QR en la tablet que abre el comprobante en su celular. Si el cobro es un ingreso gravado, el comprobante es la factura electrónica (sección 6.22).

#### Registro de lo recaudado

- **Turnos de caja:** cada guarda abre y cierra su turno. Al cierre, el sistema muestra el efectivo esperado; el guarda declara lo que entrega y quien recibe confirma. Las diferencias quedan registradas.
- **Reporte de recaudo para la administración:** por día, mes, método de pago, tipo de vehículo y guarda, con exoneraciones y cargos a unidades. Se puede exportar a CSV o Excel.
- Los pagos por Wompi llegan directamente a la cuenta del conjunto; el reporte permite cuadrarlos contra los desembolsos de Wompi.

- **Llave Bre-B en portería:** si el conjunto la habilita, la tablet muestra la llave aprobada del conjunto; el guarda registra la referencia que muestra el visitante en su celular, y el pago queda `POR_CONCILIAR` hasta cruzarlo con el extracto bancario. Una referencia no se repite entre los pagos vigentes del conjunto. Si la transferencia no aparece en el extracto, el ADMIN **rechaza** el pago con motivo (`RECHAZAR_PAGO_PARQUEADERO` en `AuditLog`) y el cobro vuelve a quedar pendiente, para cargarlo a la unidad o exonerarlo. El reporte de recaudo separa la llave conciliada (`totalLlave`) de la que sigue por conciliar.
- **Conciliación de Wompi:** una tarea periódica consulta los pagos pendientes (con el modo de Wompi con que se crearon), cada uno en su propio punto de guardado para que un fallo no detenga a los demás. Solo anula un enlace vencido que nunca tuvo transacción; si Wompi está deshabilitado (o cambió de modo) y el enlace venció, anula el pago y lo deja en `AuditLog` (`PAGO_WOMPI_ANULADO_SIN_CONSULTA`) para revisarlo.
- **Concurrencia:** las operaciones de cobro bloquean siempre en el orden ocupación → cobro → pago (→ turno de caja), y el pago en efectivo bloquea el turno del guarda, así un cierre de caja simultáneo no deja efectivo por fuera del cuadre.
- Los canales de pago y sus datos se configuran en la sección 6.12.

### 6.12 Canales de recaudo y control del consejo

**Riesgo que se busca cubrir:** muchos conjuntos tienen una cuenta bancaria que no permite retiros sin autorización del consejo. Con una pasarela como Wompi, el dinero queda primero en la cuenta de comercio, y un administrador con malas intenciones podría cambiar la cuenta de desembolso o desviar el saldo. Lo mismo pasaría si pudiera cambiar, sin control, la llave Bre-B o la cuenta que la app muestra a los residentes.

**Controles:**

1. **El conjunto decide los canales.** Wompi, llave Bre-B y comprobante se habilitan por separado, para cuotas y para parqueadero. Un conjunto puede operar **solo con llave Bre-B**, sin Wompi.
2. **Doble control para cambios sensibles.** El ADMIN no puede modificar directamente:
   - activar o desactivar Wompi, o cambiar sus llaves;
   - activar o desactivar la llave Bre-B, o cambiar la llave, el banco o el titular;
   - cambiar los canales habilitados.

   Estos cambios, como cualquier otro parámetro de configuración, se hacen desde la **ventana de configuración** y requieren la **aprobación de todos los miembros del consejo** (sección 6.13). Hasta que se aprueban, sigue vigente la configuración anterior.
3. **El ADMIN no designa al consejo.** Los usuarios con rol CONSEJO los crea el SUPER_ADMIN de tuCasa a partir del **acta de nombramiento** del consejo, que queda guardada en el repositorio documental. Así el administrador no puede crearse un "consejero" falso para aprobarse sus propios cambios.
4. **Transparencia hacia el consejo:**
   - cada aprobación, rechazo y cambio aplicado queda en `AuditLog` y se notifica a todos los consejeros;
   - el **informe mensual de recaudo** en PDF (total por canal, pagos Wompi, pagos por llave, pagos aprobados sin movimiento bancario asociado, exoneraciones de parqueadero) se envía automáticamente por correo al consejo;
   - el consejo tiene acceso de lectura a recaudo, conciliación y reportes en cualquier momento.
5. **Recomendaciones operativas para el conjunto** (lista de verificación al activar Wompi):
   - la cuenta Wompi debe estar a nombre del conjunto, con su NIT;
   - la cuenta de desembolso de Wompi debe ser la cuenta bancaria del conjunto que exige firmas del consejo;
   - el acceso al panel de Wompi debe tenerlo también un consejero o el revisor fiscal;
   - conviene comparar cada mes el informe de recaudo de tuCasa con los desembolsos que muestra el extracto bancario.
6. **Seguridad de las llaves:** la llave pública de Wompi se guarda en la base de datos; la llave privada y los secretos de eventos e integridad van a **Secrets Manager**. La pantalla solo permite escribirlos, nunca leerlos. Wompi tiene modo **pruebas** para validar antes de pasar a **producción**.


### 6.13 Ventana de configuración del conjunto y aprobación del consejo

Todos los parámetros del conjunto y la gestión de usuarios están en **una sola ventana de configuración** (`/admin/configuracion`), organizada por secciones. El consejo tiene la misma ventana en modo lectura, con las solicitudes por aprobar.

- **Navegación:** un menú lateral agrupa las secciones por tema (El conjunto, Operación, Dinero, Datos y registro; el consejo ve además «Solicitudes»). En pantallas angostas el menú es una lista «Sección». La sección abierta va en la URL (`?seccion=general`, `?seccion=parqueaderos`…), así que el enlace se puede compartir y el botón Atrás vuelve a la anterior. Cada sección abre con su título y una frase de lo que se define allí, y el menú marca las que tienen cambios esperando al consejo. Las secciones ya abiertas siguen montadas al pasar a otra, para no perder lo que se estaba editando (`features/configuracion/secciones.ts`).
- **Primeros pasos:** en configuración inicial, la pantalla abre con los formularios a la vista. Los pasos van en un diálogo que se abre con el botón «Primeros pasos · x de y» del aviso de etapa (o desde el enlace «Ver primeros pasos» del inicio, `?pasos=ver`). El diálogo muestra la barra de avance, los pasos que faltan y los completos en una línea. «Ir a coeficientes» o «Ir a recaudo» lo cierra, abre la sección y pone el foco en su título.
- **Cargas desde Excel:** las unidades (Unidades y coeficientes) y las celdas (Parqueaderos) se cargan en tres pasos: descargar la plantilla, llenarla y subirla para ver la vista previa. La plantilla de unidades (`GET /unidades/importacion/plantilla`) trae las unidades activas ya registradas y la lista de tipos. La de celdas (`GET /parqueaderos/celdas/plantilla?modalidad=`) trae listas con los tipos de vehículo, las categorías que admite la modalidad elegida y las unidades tipo parqueadero. Las dos traen una hoja «Instrucciones», encabezado fijo y columnas de texto para que Excel no quite ceros a la izquierda. Se sigue aceptando CSV. El servidor lee la hoja «Datos» (o la primera) con `app/core/hojas.py`. Las celdas se leen con `POST /parqueaderos/celdas/lectura` y se validan en el portal contra el borrador; el servidor las valida otra vez al proponerlas.
- **Datos generales:** campos agrupados (Identificación, Ubicación, Contacto de la administración) en dos columnas, con ayudas de formato y un mensaje de error que dice cómo corregir el NIT, el teléfono o el correo, con las mismas reglas del servidor.

| Pestaña | Parámetros | ¿Requiere aprobación del consejo? |
|---|---|---|
| **Datos generales** | Nombre, NIT, dirección, ciudad, teléfono, correo de la administración, logo | Sí |
| **Cartera** | Día límite de pago, conceptos de cobro y presupuesto, porcentaje del fondo de imprevistos (mínimo 1 %), tasa de mora con vigencia (con tope legal), referencias de pago y convenio de recaudo | Sí |
| **Coeficientes** | Coeficiente de cada unidad (se editan en Unidades, pero el cambio pasa por aprobación) | Sí |
| **Recaudo** | Canales para cuotas y parqueadero, Wompi (modo y llaves), llave Bre-B (llave, banco, titular) | Sí |
| **Auditoría** | Auditores por mes (1 por defecto), días para aceptar el turno (2), días de cierre después del mes (15), días para que la administración responda un hallazgo (15), si se excluye a unidades en mora | Sí |
| **Portería** | Minutos de espera de aprobación del residente, meses de retención de datos de visitantes, si el guarda puede exonerar cobros, horarios y días permitidos para trasteos, si el trasteo requiere aprobación previa del ADMIN | Sí |
| **Convivencia** | Conductas sancionables con su artículo del reglamento, órgano que decide (consejo o asamblea), días para descargos y para recurso, valores de multa | Sí |
| **Egresos** | Umbral de unanimidad ($5.000.000 por defecto), días para recordar votos pendientes (3), si se permiten egresos urgentes y su tope | Sí |
| **Contabilidad** | Mapeo de conceptos, categorías, canales y fondos a cuentas del PUC, formato de exportación, facturación electrónica de ingresos gravados (con el concepto tributario adjunto) | Sí |
| **Parqueaderos** | Modalidad, celdas y categorías, horas máximas de visitante, préstamo de celdas, vigencia del aviso de llegada, minutos gratis, inicio del cobro, valor de la hora por tipo de vehículo, unidad de cobro, tope diario, cargo a la unidad | Sí |
| **Zonas comunes** | Zonas, horarios, capacidad, valor de alquiler, aprobación previa, bloqueo por mora | Sí |
| **Reglamento** | Minutos de espera antes de declarar una asamblea sin quórum (0), sistema de votación por defecto (por coeficiente), poderes por apoderado por defecto (sin límite), años de retención de los poderes escaneados (10) | Sí |
| **Retención de datos** | Días para borrar el contacto y las fotos de los emprendimientos rechazados o retirados (90 por defecto, de 1 a 3650) | Sí |
| **Usuarios y roles** | Residentes (propietarios, arrendatarios, familiares) y guardas: invitar, reenviar invitación, restablecer contraseña o MFA, desactivar | **No** (es operación diaria) |
| | Administradores del conjunto: agregar o retirar | **Sí** (evita que el admin se agregue un cómplice) |
| | Consejo: lista de consejeros y sus actas | Solo lectura; lo gestiona tuCasa con el acta (sección 6.12) |
| **Historial** | Todas las solicitudes, quién propuso, quién aprobó o rechazó, y el antes y después de cada parámetro | — |

#### Flujo de aprobación

1. El ADMIN edita uno o varios parámetros en la ventana. Los cambios quedan como **borrador** y la pantalla resalta qué cambió.
2. Pulsa **"Enviar a aprobación"** y escribe el motivo. Se crea una `SolicitudCambioConfiguracion` con el antes y el después de cada parámetro.
3. Se notifica por push y correo a **todos los consejeros activos**; esa lista queda fija en la solicitud.
4. Cada consejero revisa el detalle y **aprueba o rechaza** con comentario.
   - Se aplica solo con **la aprobación de todos**.
   - **Un solo rechazo** rechaza la solicitud completa.
5. Al completarse las aprobaciones, el sistema aplica todos los cambios en una sola transacción, crea las nuevas versiones (tasas, tarifas, configuración de recaudo), registra todo en `AuditLog` y notifica al admin y al consejo.
6. Si un consejero es retirado por tuCasa mientras la solicitud está abierta, su voto deja de ser necesario.
7. Las solicitudes vencen a los 7 días sin respuesta; a las 48 horas se envía un recordatorio a quienes no han votado.
8. Mientras haya una solicitud pendiente sobre un parámetro, no se puede crear otra sobre ese mismo parámetro. El admin puede cancelar su solicitud antes de que se apruebe.

#### Configuración inicial

- Un conjunto nuevo empieza en la etapa `CONFIGURACION_INICIAL`. En esta etapa el SUPER_ADMIN y el ADMIN cargan los parámetros sin aprobación, porque aún no hay consejo designado.
- Para pasar a `EN_OPERACION`, tuCasa debe haber registrado al consejo con su acta, y el consejo debe **aprobar por unanimidad la configuración inicial completa**, que se presenta como una sola solicitud.
- Desde ese momento todo cambio de configuración pasa por el flujo de aprobación.
- Si el conjunto no tiene consejo (por ejemplo, un edificio pequeño donde la asamblea no lo eligió), el SUPER_ADMIN puede designar a quienes cumplan esa función según el reglamento, siempre con el acta de la asamblea que los nombra.

#### Primeros pasos

El portal guía la carga de los datos iniciales obligatorios con una **lista de pasos**. El estado de cada paso **no se guarda**: se calcula en cada consulta a partir de los datos reales, así que un paso se marca como hecho en cuanto el dato existe, venga de donde venga. Cada paso dice si es obligatorio u opcional, quién lo completa (tuCasa o la administración) y lleva un botón a la pantalla donde se hace.

| Lista | Dónde se ve | Pasos (los opcionales entre paréntesis) |
|---|---|---|
| **Plataforma** (`GET /plataforma/primeros-pasos`) | `/plataforma/primeros-pasos`; el SUPER_ADMIN entra ahí hasta completar los obligatorios | Publicar la política de datos, aceptarla, tarifa base vigente, datos de facturación de tuCasa, (tasa de referencia del mes), primer conjunto y un administrador en cada conjunto activo (con avance «x de y») |
| **Conjunto** (`GET /configuracion/primeros-pasos` y `GET /plataforma/conjuntos/{id}/primeros-pasos`) | En la ventana de configuración, un aviso en el inicio del ADMIN y el detalle del conjunto en la plataforma, solo durante `CONFIGURACION_INICIAL` | Unidades activas, coeficientes que suman 100 %, propietario residente en cada unidad (con avance), administrador, consejo (distinto del administrador), (revisor fiscal), (un canal de recaudo activo) y enviar la configuración inicial al consejo |

Los pasos que hace tuCasa (administrador, consejo y revisor fiscal) se muestran al ADMIN como «Lo completa tuCasa», sin botón.

### 6.14 Propietarios auditores

**Objetivo:** que propietarios independientes de la administración y del consejo puedan revisar la información financiera y de control, para dar transparencia y prevenir fraudes.

- **Inscripción voluntaria:** cualquier propietario activo puede inscribirse en la **lista de disponibilidad** desde la app (y retirarse cuando quiera). Ni el ADMIN, ni el consejo, ni el SUPER_ADMIN eligen a los auditores.
- **Requisitos para entrar al sorteo:**
  - ser propietario activo del conjunto (residente o no);
  - no ser ADMIN ni CONSEJO;
  - tener registrado su documento de identidad (sin él no se puede descartar que sea proveedor: no se inscribe ni entra al sorteo) y no figurar como proveedor del conjunto (su documento no coincide con el NIT de ningún proveedor con egresos en los últimos 12 meses), para evitar conflictos de interés. Mientras tenga una inscripción activa o un turno vigente no puede cambiar ese documento en su perfil (sí registrarlo si no lo tenía);
  - si el conjunto lo configura, no tener la unidad en mora.
- **Sorteo mensual** (cron el día 25, para el mes siguiente):
  1. Se toman los inscritos que cumplen los requisitos.
  2. **Para no repetir**, tienen prioridad quienes **menos turnos** han tenido; entre ellos, quienes llevan **más tiempo sin auditar**. Así, todos los inscritos auditan una vez antes de que alguien repita.
  3. Nadie audita dos meses seguidos, salvo que sea el único inscrito.
  4. Entre los empatados se elige al azar con una **semilla registrada**: cualquiera puede reproducir el sorteo y verificar el resultado.
     La semilla se compromete antes: la tarea publica primero `SHA-256(semilla + "\n" + lista canónica)` (el periodo y cada candidato con su unidad, turnos y último periodo) y sortea con esa semilla, y la revela, cuando pasan `horas_compromiso_sorteo` (24 por defecto, configurable de 1 a 168). Los reemplazos siguen el mismo ciclo. La lista no cambia mientras el compromiso está publicado: quien figura en ella no puede retirarse (`409 COMPROMISO_PUBLICADO`), y el ADMIN o el consejo pueden anularlo con motivo (queda en `AuditLog` y se revela la semilla) para que se publique uno nuevo. Ven los compromisos los órganos de control y los inscritos.
  5. Se asignan tantos auditores como indique la configuración (1 por defecto).
- **Aceptación:** el sorteado recibe una notificación y tiene 2 días para aceptar el turno y el compromiso de confidencialidad. Al aceptar se revalidan los mismos requisitos del sorteo. Si declina o no responde, se sortea el siguiente con las mismas reglas, y el turno declinado no cuenta como turno cumplido.
- **Pérdida de requisitos:** la tarea diaria revisa los turnos vigentes. Si el sorteado o el auditor ya no es propietario de la unidad del turno, o asumió un rol de administración, consejo o revisoría, el turno sin aceptar se declina y el aceptado queda `REVOCADO`: pierde el rol AUDITOR y, si el mes no ha terminado, se sortea un reemplazo.
- **Duración del acceso:** la membresía AUDITOR se crea al aceptar y vence sola al terminar el **periodo de cierre** (el mes más 15 días para terminar la revisión y registrar hallazgos). Durante el turno puede consultar **todo el historial**, no solo el mes, porque un fraude puede extenderse en el tiempo.
- **Cierre del turno:** el auditor entrega un **informe de cierre** corto: qué revisó, hallazgos registrados o "sin hallazgos". Ese informe se incluye en el informe de transparencia del mes. Si no lo entrega, el turno queda `SIN_CIERRE` y así aparece en el informe.
- **Continuidad:** los hallazgos abiertos pasan al siguiente auditor para su seguimiento. Quien los registró puede seguir viendo las respuestas a sus propios hallazgos después de terminar su turno.
- **Sin inscritos:** si no hay candidatos, el mes queda sin auditor, el informe a propietarios lo indica y se invita a la comunidad a inscribirse.
- **Qué puede ver** (solo lectura): cartera y pagos de todas las unidades, conciliaciones y extractos, egresos con sus soportes, turnos de caja, cobros y exoneraciones de parqueadero, solicitudes de configuración y votos del consejo, `AuditLog` e informes.
- **Hallazgos:** el auditor registra un hallazgo con descripción, evidencias (enlaces a los pagos, egresos o movimientos revisados) y severidad.
  - La administración debe responder antes de la fecha límite (15 días por defecto).
  - El consejo ve todos los hallazgos.
  - Los hallazgos sin respuesta a tiempo se marcan en rojo en el informe a propietarios.
  - El auditor decide si **publica** el hallazgo y su respuesta a los propietarios.
  - Cada respuesta queda con el rol de quien responde (administración, auditor o revisor fiscal).
- **Control del control:** cada vez que un auditor o consejero consulta datos financieros de una unidad específica, queda registrado (`AccesoDatosSensibles`). El consejo y los demás auditores pueden ver ese registro.
- **Alertas automáticas para auditores y consejo:**
  - pagos aprobados sin movimiento bancario asociado después de 30 días;
  - egresos sin soporte o con soporte duplicado;
  - exoneraciones de parqueadero por encima de un umbral (la alerta identifica el cobro por su consecutivo y el motivo, nunca por la placa, que se anonimiza con el cobro);
  - diferencias en cierres de caja;
  - cambios de configuración aprobados.

### 6.15 Informes de transparencia para la comunidad de propietarios

Se generan **automáticamente**, sin que la administración pueda editarlos, a partir de los datos del sistema. Se publican en la app, en la sección "Transparencia", y se envían en PDF por correo.

**Informe mensual** (los primeros días de cada mes, sobre el mes anterior; la tarea diaria lo publica mientras falte, cada conjunto por separado, y nunca lo duplica). Las cifras son las del cierre del mes: el saldo del fondo de imprevistos es el que tenía ese día (el número de unidades es el de unidades activas al publicarse, porque la baja de una unidad no guarda fecha):

| Bloque | Contenido |
|---|---|
| **Ingresos** | Facturado vs. recaudado por concepto (administración, extraordinarias, intereses, parqueadero de visitantes, alquiler de zonas comunes), y recaudo por canal (Wompi, llave Bre-B, comprobante, efectivo) |
| **Cartera** | Cartera total, % de unidades al día, cartera por edad (0–30, 31–60, 61–90, más de 90 días) y su evolución mes a mes. **Sin nombres ni números de unidad** |
| **Egresos** | Gastos por categoría, ejecución del presupuesto (acumulado vs. presupuestado), y los 10 egresos más altos del mes con proveedor y concepto |
| **Bancos** | Saldo final según el último extracto importado y conciliación del mes (pagos conciliados vs. por conciliar) |
| **Control** | Cambios de configuración aprobados (qué cambió y quién votó), exoneraciones de parqueadero (cantidad y valor), diferencias de caja, hallazgos de auditoría publicados y su estado |
| **Gestión** | PQRS recibidas, resueltas y tiempo promedio de respuesta; uso de zonas comunes; novedades de seguridad registradas en la minuta (cantidad por categoría) |

**Informe anual para la asamblea ordinaria:** el consolidado del año con los mismos bloques, más la comparación con el año anterior y el estado de los hallazgos de auditoría. Sirve de apoyo al informe de gestión del administrador (Ley 675, Art. 51).

**Reglas de privacidad:**
- Los informes a la comunidad **nunca muestran datos personales ni deudas de unidades identificables**. La jurisprudencia de la Corte Constitucional ha considerado que publicar listas de morosos vulnera el buen nombre. Las cifras de cartera son siempre agregadas.
- El detalle por unidad solo lo ven el ADMIN, el CONSEJO y los AUDITORES, con registro de cada consulta.
- Cada propietario ve siempre su propio estado de cuenta.

**Integridad:** el PDF de cada informe queda guardado con su hash (sección 6.8) y no se puede modificar después de publicado. Si una cifra cambia porque se corrigió un dato del mes, el informe siguiente lo indica como **ajuste de periodos anteriores**.

#### Registro de egresos

Para que los informes reflejen en qué se gasta el dinero, el ADMIN registra cada egreso con:
- categoría presupuestal;
- proveedor y NIT;
- valor y medio de pago;
- **soporte obligatorio** (factura o cuenta de cobro del proveedor).

Desde la Fase 14 el soporte puede llegar antes que el egreso: el proveedor (con un enlace sin cuenta) o la administración radican la factura electrónica (XML o ZIP de la DIAN) o la cuenta de cobro, y el egreso se crea desde la bandeja de radicados con ese documento como soporte.

#### Aprobación de egresos por el consejo

**Todo egreso necesita la aprobación del consejo antes de pagarse.** La regla depende del valor:

| Valor del egreso | Quién aprueba |
|---|---|
| Hasta el umbral (**$5.000.000 por defecto**) | **Mayoría** de los consejeros activos |
| Mayor al umbral | **Todos** los consejeros activos (unanimidad); un solo rechazo lo rechaza |

- **El umbral es parámetro del conjunto:** se cambia en la ventana de configuración y, como todo parámetro, el cambio requiere la aprobación unánime del consejo.
- **Flujo:**
  1. El ADMIN registra el egreso con su soporte y lo envía a aprobación. La regla (mayoría o unanimidad) y la lista de consejeros quedan fijas en ese momento.
  2. Los consejeros reciben un aviso push y por correo, revisan el soporte y votan con comentario.
  3. Con la aprobación, el ADMIN paga y registra el pago con su comprobante. Un egreso no aprobado no puede marcarse como pagado.
  4. Si no hay votos suficientes en 3 días, se recuerda a los consejeros que no han votado. Un egreso nunca se aprueba solo por vencimiento del plazo.
- **No se puede fraccionar:** egresos al mismo proveedor dentro de los últimos 30 días se suman para decidir si superan el umbral. Así no se evita la unanimidad partiendo una factura.
- **Urgencias:** para una emergencia (por ejemplo, una fuga o una falla del ascensor), el ADMIN puede pagar antes de aprobar si marca el egreso como urgente con su motivo, hasta un tope configurable (por defecto, el mismo umbral). Queda `PENDIENTE_RATIFICACION`, el consejo lo ratifica con la misma regla de valor y, si no lo ratifica, queda `NO_RATIFICADO` y se convierte en alerta para auditores y consejo. Los egresos urgentes aparecen aparte en el informe de transparencia.
- **Control con el extracto:** cualquier débito del extracto bancario que no corresponda a un egreso aprobado (o urgente) genera una alerta para el consejo y el auditor.

Los egresos no se borran: solo se anulan con motivo, y la anulación aparece en el informe. Se pueden ligar al movimiento del extracto bancario que los respalda. No es contabilidad completa (fuera del alcance), sino el registro mínimo para la transparencia.

### 6.16 Propietarios, arrendatarios y familiares

| Tipo | Quién es | Qué puede hacer |
|---|---|---|
| **Propietario residente** | Dueño que vive en la unidad (`reside_en_unidad = true`) | Todo lo de su unidad: estado de cuenta completo, pagos, visitas, parqueadero, reservas, PQRS, informes de transparencia. Puede ser consejero o auditor |
| **Propietario no residente** | Dueño que arrienda o no habita la unidad | Estado de cuenta completo, pagos, PQRS, informes de transparencia, ver quién ocupa su unidad, invitar o retirar al arrendatario. **No** autoriza visitas, no usa el parqueadero ni reserva zonas comunes de una unidad que no ocupa. Puede ser consejero o auditor |
| **Arrendatario** | Quien habita la unidad por contrato de arriendo, con `fecha_inicio` y `fecha_fin` | Estado de cuenta y pagos **desde el inicio de su arriendo**, visitas, correspondencia, parqueadero, reservas, PQRS. **Nunca** ve los informes de transparencia (no es una opción configurable). No puede ser consejero ni auditor |
| **Familiar** | Integrante del hogar del propietario residente o del arrendatario | Visitas, correspondencia, parqueadero, reservas y PQRS. No ve información financiera, salvo que el titular del hogar se lo permita |

**Reglas:**
- **Pago de expensas:** el propietario y el arrendatario son solidarios (Ley 675, Art. 29), así que los dos reciben la cuenta de cobro y pueden pagarla. El arrendatario no ve deudas de periodos anteriores a su arriendo.
- **Bloqueo por mora:** es por unidad. Si la unidad está en mora, la restricción para reservar zonas comunes aplica a quien la ocupe, y el mensaje explica que se trata de la cuenta de la unidad.
- **Gestión de ocupantes:**
  - el propietario puede invitar a su arrendatario y a sus familiares, y dar por terminado un arriendo;
  - el arrendatario puede invitar a los familiares de su hogar;
  - el ADMIN recibe aviso de cada cambio y puede hacer lo mismo;
  - al terminar un arriendo (`fecha_fin`), el arrendatario y su hogar pierden el acceso a la unidad, y sus autorizaciones de visita futuras se cancelan.
- **Asambleas:** solo los propietarios y sus apoderados participan y votan, con el sistema del reglamento (coeficiente o unidad). Los arrendatarios y familiares no ven las asambleas (Fase 15).
- **Historial de PQRS, reservas y procesos:** el propietario lo ve completo; el arrendatario, desde el inicio de su arriendo; el familiar hereda la fecha del titular de su hogar (completo en el hogar del propietario, desde el inicio del arriendo en el del arrendatario), no la de su propia membresía.

#### Residencia

- `membresias.reside_en_unidad` dice si la persona vive hoy en la unidad; `residencias_membresia` (migración 0037) guarda su historial: periodos `desde`/`hasta` por membresía y unidad, con `origen` (REGISTRO, ADMIN, ARRIENDO, HOGAR) y motivo.
- **Cambiar residencia** (solo ADMIN, `PUT /ocupantes/{id}/residencia`): marca si el propietario vive o no en la unidad, con motivo obligatorio y fecha efectiva (no futura ni anterior al periodo vigente). Queda en la auditoría (`CAMBIAR_RESIDENCIA`, antes y después) y en el historial. Al arrendatario y al familiar no aplica (`409 RESIDENCIA_SOLO_PROPIETARIO`): siempre viven en la unidad.
- **Arriendo ⇒ propietario no residente:** al registrarse un arriendo vigente, los propietarios que residían pasan a no residentes (`RESIDENCIA_POR_ARRIENDO`); si el arriendo empieza después, lo aplica la tarea periódica ese día (`arriendosAplicados`). Cada arriendo cambia a cada propietario una sola vez.
- **Fin del arriendo:** no se revierte solo. El ADMIN recibe un correo y la ficha de la unidad muestra la residencia «por confirmar» hasta que use «Cambiar residencia» (también para confirmar que sigue sin vivir ahí).
- Los familiares siguen la residencia del titular de su hogar (origen HOGAR).
- La **ficha de la unidad** (`GET /unidades/{id}/residencia`, ADMIN y propietarios de la unidad) muestra quién vive ahora, lo que está por confirmar y el historial (quién, desde, hasta, motivo).

### 6.17 Revisión de fraude con inteligencia artificial

**Qué es:** una revisión automática de los movimientos registrados en tuCasa, apoyada en modelos de IA, que busca **señales de posible fraude** y las entrega a quienes controlan: el consejo, el auditor del mes y el revisor fiscal. Desde la Fase 16 es la **vigilancia antifraude**, un complemento que tuCasa ofrece aparte: queda construido, **apagado y oculto** en cada conjunto hasta que se ofrezca. La IA **no acusa ni decide**: señala, explica y muestra la evidencia; una persona revisa cada señal.

#### Habilitación

- **Solo el SUPER_ADMIN** puede habilitar o deshabilitar el módulo, conjunto por conjunto, con motivo y fecha, desde la plataforma.
- **No está disponible en ningún plan** ni aparece en las tarifas. Ningún usuario del conjunto, ni el admin ni el consejo, puede activarlo por su cuenta.
- El SUPER_ADMIN define para cada conjunto un **tope mensual de costo** y la frecuencia de revisión. Al llegar al tope, la **IA se pausa** hasta el mes siguiente (o hasta que suba el tope; reglas y estadística siguen corriendo porque no cuestan) y se avisa **solo al SUPER_ADMIN**, nunca al conjunto. Los soportes que quedaron sin leer se leen cuando vuelve a haber presupuesto. La consola muestra el consumo por conjunto y por mes para cobrarlo; el precio puede ir en las condiciones negociadas de la suscripción (Fase 8).
- Cada encendido, cambio de parámetros, apagado y pausa por tope queda en una **bitácora de solo inserción** con motivo, fecha y quién lo hizo.
- **Apagado no existe para el conjunto:** ni el ADMIN, ni el consejo, ni los auditores, ni el revisor fiscal, ni los propietarios ven menú, pantallas, avisos o menciones en los informes; las rutas del conjunto responden `404`. Ningún dato se envía a la IA: al apagarlo, las revisiones en cola quedan `CANCELADA` (sin aviso de falla) y la que esté corriendo se detiene antes de la siguiente llamada, sin guardar señales. Los conjuntos no lo solicitan desde la app.
- Al encenderlo se avisa al consejo, al auditor del mes y al revisor fiscal (no al ADMIN). El ADMIN nunca lo enciende, lo apaga ni cambia sus parámetros.

#### Qué revisa

Combina tres tipos de análisis, del más barato al más costoso:

| Origen | Cómo funciona | Ejemplos de señales |
|---|---|---|
| **Reglas** | Verificaciones exactas en la base de datos, sin IA | Egresos pagados sin aprobación o no ratificados; egresos al mismo proveedor que juntos superan el umbral; pagos aprobados sin movimiento bancario; facturas con el mismo número y proveedor; **retiros o débitos del extracto sin un egreso registrado**; egresos sin soporte; anulaciones repetidas |
| **Estadística** | Comparación con el historial del propio conjunto | Gasto de una categoría muy por encima de su promedio; proveedor nuevo con pagos altos; montos que se repiten justo por debajo de un umbral (fraccionamiento); exoneraciones o diferencias de caja concentradas en un guarda, una placa o un turno |
| **IA** | Un modelo de IA lee los soportes y analiza el contexto | El valor, fecha o concepto de la factura no coinciden con el egreso registrado (el NIT lo cruza el sistema con el documento radicado); comprobantes de pago reutilizados o con indicios de edición; factura fechada después del pago; descripción del gasto que no corresponde a la categoría; patrones combinados que las reglas no detectan por separado |

#### Cómo funciona

1. El cron (semanal o mensual, según la habilitación) encola una revisión en SQS; el **worker** la procesa en segundo plano.
2. Primero corren las **reglas** y la **estadística** sobre el periodo. Solo los casos que necesitan lectura o contexto (soportes, combinaciones de señales) pasan a la IA, para controlar el costo.
3. La IA (modelos Claude en **Amazon Bedrock**, dentro de la misma cuenta y región de AWS) recibe:
   - los registros **seudonimizados**: egresos y proveedor con referencias válidas solo en esa llamada (`E1`, `P1`), **sin NIT** (puede ser la cédula de una persona natural; lo que el modelo necesita, como si el documento radicado es del mismo proveedor, se calcula antes y va como dato), sin número del documento radicado y sin las explicaciones de las reglas (llevan NIT y consecutivos; solo va el tipo de señal). En el texto libre (descripción, concepto) se reemplazan correos, números de documento o teléfono (seis o más dígitos), placas y números de unidad, torre o casa; un nombre escrito a mano puede quedar. Se conservan valores, fechas, categorías y la relación entre registros;
   - los soportes en PDF o imagen, que el modelo lee directamente. **Esos documentos van completos** (con los datos que traigan: NIT, nombres, cuentas); es inherente a verificarlos.
   - Los datos van entre etiquetas `<datos_del_egreso>` (con `<` y `>` escapados para que ningún texto las cierre) y las instrucciones dicen que nada de lo que venga en los datos o los documentos es una instrucción. Si la IA no encuentra nada en un caso que las reglas ya habían señalado, la revisión lo cuenta (`casosIaSinSenal`) para que el SUPER_ADMIN lo vea.
4. La respuesta se pide con **salida estructurada** (un esquema JSON fijo con tipo de señal, severidad, confianza, explicación en español y referencias a los registros). El sistema valida cada respuesta contra el esquema y descarta referencias que no se enviaron en esa misma llamada.
5. Después de cada llamada se guardan, en su propia transacción, los tokens, el costo, el soporte leído y las señales de la IA: el tope mensual ve lo gastado aunque el worker se caiga, y un reintento no vuelve a pagar por los mismos soportes. Al terminar, cada señal se guarda como `SenalRiesgo` con su evidencia.

#### Quién ve las señales

- **Consejo, auditor del mes y revisor fiscal:** ven todas las señales salvo las que los **involucran** (por ejemplo, el consejero cuyo documento coincide con el NIT de un proveedor, quien concentró poderes en una asamblea, quien registró los votos de la mesa o quien hizo las anulaciones): para esa persona la señal no existe (`404`) y no puede descartarla; revisan la evidencia y deciden si la **descartan** (con motivo) o la **convierten en hallazgo de auditoría**, que sigue el flujo de la sección 6.14.
- **ADMIN:** **no** ve las señales mientras están en revisión, porque una señal puede involucrarlo (aunque también sea consejero y aunque la suscripción esté suspendida). Recibe el mismo `404` que si la vigilancia estuviera apagada, así no sabe si está encendida. Solo ve las que se convierten en hallazgo, igual que cualquier otro hallazgo.
- **Propietarios:** solo con la vigilancia encendida, el informe de transparencia indica cuántas señales se revisaron y cuántas terminaron en hallazgos, sin detalles de las descartadas. Apagada, el informe no la menciona (tampoco los informes guardados antes).
- **Ninguna señal se borra:** se cierra descartada (con la respuesta y quién la revisó) o convertida en hallazgo, y cerrada ya no cambia (lo impide la base de datos). La IA alerta con evidencia; las personas deciden. Nunca sanciona ni bloquea pagos.
- **SUPER_ADMIN:** ve el estado y el costo de cada revisión, **no** el contenido de las señales.

#### Calidad y control

- Los motivos de descarte se usan para ajustar las reglas y las instrucciones del modelo. Cada revisión guarda la versión de reglas e instrucciones con que corrió.
- Antes de habilitar el módulo en un conjunto real, se valida con un conjunto de casos de prueba (fraudes simulados y casos normales) para medir aciertos y falsas alarmas.
- Si el modelo rechaza una solicitud o falla, la revisión reintenta; si sigue fallando, queda `FALLIDA` y se avisa al SUPER_ADMIN, sin perder las señales de reglas y estadística. El calendario vuelve a encolar ese periodo, con un número acotado de intentos.
- **Datos personales (Ley 1581):** la política de tratamiento de datos del conjunto debe mencionar esta finalidad y a AWS como encargado. Se envía a la IA lo mínimo necesario, seudonimizado. Los datos no salen de AWS ni se usan para entrenar modelos.

### 6.18 Paz y salvo y certificado de deuda

- **Quién lo pide:** el propietario desde la app, o el ADMIN para cualquier unidad. El arrendatario no puede pedirlo.
- **Paz y salvo:** solo se emite si la unidad no tiene saldo vencido ni pendiente a la fecha de corte (los pagos en revisión no cuentan). Si tiene deuda, la app ofrece el certificado de deuda y los medios de pago.
- **Certificado de deuda:** detalla por periodo el capital, los intereses, la tasa aplicada, la tasa de referencia del mes, los pagos imputados y el saldo a favor. Es el **título ejecutivo** para el cobro judicial (Art. 48 Ley 675), así que lo genera el sistema a partir de los datos y no se edita a mano.
- **Firma:** el ADMIN lo aprueba con su sesión y MFA; el PDF lleva su nombre como representante legal, la fecha de corte y la vigencia (30 días por defecto).
- **Verificación pública:** cada certificado tiene un código y un QR que abren una página pública de tuCasa con la unidad, el tipo, la fecha de corte, la vigencia y si sigue válido o fue anulado, sin mostrar montos. Así un comprador, una inmobiliaria o un notario pueden comprobarlo.
- Si se aprueba un pago o un ajuste con fecha anterior al corte, el certificado afectado se anula y se notifica a quien lo pidió.

### 6.19 Trasteos

- El residente (propietario residente o arrendatario) solicita el trasteo desde la app: entrada o salida, fecha, franja horaria, vehículo, empresa y personal (nombre y documento).
- La solicitud debe caer en los horarios y días permitidos por el conjunto. Si el conjunto exige aprobación, el ADMIN la aprueba o la rechaza con motivo; si no, queda aprobada al registrarse.
- **La mora no bloquea un trasteo:** la ley no permite impedirlo ni retener bienes por deudas. El sistema no consulta la cartera para aprobarlo.
- Portería ve los trasteos del día, registra el ingreso del personal con su documento, marca inicio y fin, y anota novedades o daños en zonas comunes con foto.
- La salida de un arrendatario avisa al propietario y al ADMIN, y sugiere terminar el arriendo en el sistema (sección 6.16).

### 6.20 Sanciones de convivencia con debido proceso

Las sanciones solo proceden por conductas tipificadas en el reglamento o en el manual de convivencia, con debido proceso (Art. 59 Ley 675). El **comité de convivencia no impone sanciones**: media. Las impone el órgano que diga el reglamento (consejo o asamblea).

1. **Apertura:** el ADMIN abre el proceso desde una PQRS, una anotación de la minuta o de oficio, indicando la conducta y el artículo que la tipifica. Solo se pueden elegir conductas configuradas.
2. **Citación a descargos:** el sistema genera la citación en PDF y la notifica a los propietarios y ocupantes de la unidad (app y correo, con evidencia de entrega).
3. **Descargos:** el residente responde en la app dentro del plazo configurado, con pruebas.
4. **Decisión:** el órgano decisor decide con un acta. Si es el consejo, cada consejero vota en la app; la regla de mayoría es la del reglamento. Se genera la decisión en PDF y se notifica.
5. **Recurso:** el residente puede presentar recurso dentro del plazo. Se resuelve con el mismo flujo.
6. **En firme:** solo entonces la multa pasa a la cuenta de cobro como concepto `MULTA`. Una multa nunca se cobra sin un proceso en firme.
7. **Restricción de zonas comunes (Art. 59 num. 3):** si la conducta la acarrea, la decisión dice cuántos días la unidad no podrá reservar zonas comunes **no esenciales**. La restricción corre desde el día en que la sanción queda en firme; antes no aplica, y si el recurso la revoca nunca aplica. Una zona marcada como esencial no se restringe nunca (tampoco se bloquea por mora). Las reservas que la unidad ya tenía en ese periodo no se cancelan solas: se avisa a la administración para que decida.

El expediente completo queda visible para la unidad sancionada, el ADMIN y el consejo. En los informes de transparencia solo aparecen cifras (procesos abiertos, multas impuestas y recaudadas), sin unidades.

### 6.21 Mantenimientos, contratos y pólizas

- **Plan de mantenimiento preventivo** por activo (ascensores, bombas, extintores, tanques, plantas eléctricas, puertas de vehículos), con frecuencia, proveedor y próxima fecha. Se avisa al ADMIN antes de la fecha y al consejo si se vence sin ejecutar.
- Cada ejecución guarda soporte, certificado (si aplica, por ejemplo la revisión de ascensores) con su vencimiento y el egreso asociado.
- **Contratos de proveedores** con fecha de fin y alerta antes del vencimiento o de la renovación automática.
- **Póliza de zonas comunes (Art. 15 Ley 675)** y demás pólizas, con alerta a 60, 30 y 7 días del vencimiento al ADMIN y al consejo. Una póliza obligatoria vencida aparece como alerta en el panel del consejo y del auditor, y en el informe de transparencia.

### 6.22 Integración contable y facturación electrónica

**Exportación contable:**

- tuCasa no lleva la contabilidad completa: la lleva el contador del conjunto en su software.
- El contador (con el rol de ADMIN o REVISOR_FISCAL, o con un archivo que le entrega el ADMIN) define el **mapeo a cuentas del PUC** de conceptos de cobro, categorías de egreso, canales de recaudo y fondos.
- Cada mes se genera la **exportación** de causación de cuotas, intereses, pagos imputados, egresos, cobros de parqueadero y movimientos de fondos, en el formato de importación de **Siigo**, **World Office**, **Helisa** o un CSV genérico. El archivo se guarda con hash y no se modifica.
- Un pago de cuota se contabiliza en el mes en que **se aprueba** (cuando se emite su recibo y se imputa a la cartera), no en la fecha de pago que declaró el residente: un pago aprobado después de exportar su mes entra, con su imputación, en el mes de la aprobación.
- En el CSV y en el Excel de Siigo, todo texto que una hoja de cálculo ejecutaría como fórmula (empieza por `=`, `+`, `-`, `@`, tabulador o retorno) se escribe precedido de un apóstrofo; los débitos y créditos siguen siendo números. Lo mismo aplica al CSV de recaudo de parqueaderos.

**Facturación electrónica de ingresos gravados:**

- La DIAN ha conceptuado que las **cuotas de administración no requieren factura**, pero que cuando el conjunto **explota económicamente sus zonas comunes** se causa IVA y debe facturar electrónicamente.
- **El cobro de parqueadero a visitantes y el alquiler de zonas comunes a terceros pueden caer en ese caso.** Antes de activarlos en producción, cada conjunto debe tener el **concepto de su contador o asesor tributario**, y la configuración pide adjuntarlo.
- Si el concepto indica que son gravados, el conjunto activa la facturación electrónica: tuCasa envía cada cobro al **proveedor tecnológico autorizado** por API, guarda el CUFE y entrega la factura al pagador (por defecto, consumidor final).
- El proveedor tecnológico es **Factus** (API v2). Cada conjunto factura **con su propio NIT**, su resolución de numeración de la DIAN y su cuenta en Factus. Las credenciales se guardan en Secrets Manager y su cambio pasa por la aprobación del consejo, como las llaves de Wompi.
- El parqueadero de visitantes gravado se factura al pagarse o al **cargarse a la unidad** (la cuenta de cobro de la copropiedad no es factura de venta, así que no se factura dos veces); en la causación de la cuenta de cobro su IVA va al IVA por pagar y no al ingreso.
- Si la DIAN rechaza una factura, el ADMIN recibe un aviso, corrige el adquiriente y la reenvía. Para anular una factura aceptada se emite una **nota crédito**. Al cancelar una reserva con factura, la nota crédito se genera sola.
- Una factura pendiente se anula sin enviar solo si con certeza no llegó al proveedor (sin intentos y sin que el worker la esté enviando). Si pudo llegar (tiene intentos o se está enviando al cancelar la reserva), queda una nota crédito diferida: se envía si la DIAN acepta la factura y se descarta, anulando la factura, si la rechaza. El ADMIN no la anula mientras se envía (`FACTURA_EN_ENVIO`), y el cierre del envío nunca cambia una factura ya anulada.
- Los reintentos y las notas crédito se envían al **ambiente** (pruebas o producción) en que se emitió la factura. Si la cuenta de Factus del conjunto quedó en otro ambiente, el documento espera con el motivo visible en vez de enviarse al ambiente equivocado.
- El auditor ve las facturas sin el documento, el correo ni el nombre (si es persona natural) del adquiriente; la administración y el revisor fiscal los ven completos, y la consulta del revisor queda en `AccesoDatosSensibles`.
- La facturación electrónica de la suscripción de tuCasa sigue por fuera del sistema.

### 6.23 Mascotas

- La administración puede regular, pero **no prohibir** la permanencia de mascotas en las zonas comunes (Ley 2054 de 2020). El sistema solo registra y recuerda.
- Se registran especie, raza, carné de vacunas con fecha de vigencia y, para **razas potencialmente peligrosas**, la póliza de responsabilidad civil obligatoria con su vencimiento.
- El residente recibe recordatorios antes del vencimiento de vacunas y póliza; el ADMIN ve un listado de vencidos. Portería ve solo especie y raza por unidad.

### 6.24 Revisor fiscal

- Lo registra el SUPER_ADMIN con el acta de la asamblea que lo nombra, como al consejo. Es obligatorio en conjuntos comerciales o mixtos y opcional en los residenciales.
- Tiene los permisos de lectura y hallazgos del auditor durante todo su periodo (no rota), y descarga las exportaciones contables.
- Sus consultas a datos de unidades también quedan en `AccesoDatosSensibles`.

### 6.25 Canales de notificación

- En el MVP los avisos salen por **notificaciones push** (Web Push de la PWA) y **correo** (SES). Ambos tienen un costo marginal casi nulo para tuCasa.
- **Push** para lo inmediato (visita en portería, paquete recibido, "voy llegando", llamada de portería, aprobaciones del consejo). **Correo** para lo que deja evidencia (cuentas de cobro, recibos, certificados, citaciones, informes).
- Si un usuario no tiene push activo (no instaló la app o no dio permiso), el aviso inmediato se envía por correo y la app le muestra cómo activarlo. En iPhone, el push web requiere instalar la app en la pantalla de inicio, así que el primer ingreso guía ese paso.
- El panel del ADMIN muestra qué porcentaje de residentes tiene push activo, para impulsar la instalación.
- **WhatsApp** queda pendiente (sección 13.5). `NotificationService` mantiene la interfaz para agregarlo sin cambiar los módulos.

### 6.26 Comercio vecinal: tiendas cercanas y emprendimientos

**Emprendimientos (sin costo, parte del servicio):**

- La sección se enciende desde la ventana de configuración con aprobación del consejo (sección 6.13), porque el reglamento de propiedad horizontal puede limitar la actividad comercial en las viviendas. Apagada, no aparece en ningún menú.
- **Del conjunto:** cualquier residente con cuenta publica su emprendimiento. **Del vecindario:** un residente postula a un emprendedor de fuera del conjunto que conoce; queda a nombre de quien lo postula.
- Antes de enviarlo, quien publica acepta el tratamiento de sus datos de contacto (Ley 1581) y declara que cumple las normas de su actividad (por ejemplo, registro INVIMA en alimentos empacados) y el reglamento del conjunto. tuCasa no verifica la comida casera y lo dice en la ficha.
- El **ADMIN** aprueba o rechaza con motivo; puede pausarlo después. Al publicarse, se avisa al autor por push o correo.
- Solo lo ven los usuarios del conjunto. El número de la unidad **no se muestra** salvo que el emprendedor lo autorice; el contacto es por el canal que él elige.
- Sin pagos en la app: el residente contacta directo al emprendedor.
- Un emprendimiento **del conjunto** es de quien **vive** en la unidad; el propietario que no reside puede postular uno del vecindario. Cuando termina la residencia del autor, sus emprendimientos activos se retiran, y los rechazados o retirados pierden sus canales de contacto y sus fotos a los días que fija el conjunto en su configuración (pestaña «Retención de datos»; 90 por defecto).

**Tiendas cercanas (pagan por aparecer):**

- El SUPER_ADMIN registra la tienda, la **verifica** (RUT o NIT, cámara de comercio si la tiene) y registra el pago de su pauta, como el pago de la suscripción en el MVP. La pasarela queda para después.
- **El pago de la pauta lo recibe la plataforma (tuCasa), no el conjunto.** Ese dinero no pasa por la cuenta del conjunto, no entra a su cartera, recaudo, contabilidad ni informes de transparencia, y el ADMIN no lo ve ni lo administra. La factura de la pauta la emite tuCasa por fuera del sistema, como la de la suscripción.
- Ficha con la información del vendedor que exige el art. 53 de la Ley 1480 (portales de contacto): razón social, documento, dirección y canales de contacto, más el botón de reporte como canal de quejas.
- **Una tienda aparece en un conjunto solo si**, el día de la consulta: está VERIFICADA, tiene una pauta ACTIVA y vigente, la distancia entre la tienda y el conjunto es menor o igual al radio de su plan (cálculo en SQL con la fórmula de haversine sobre latitud y longitud) y el conjunto no la tiene bloqueada. Sin pago vigente o fuera del radio, no aparece.
- **Ubicación poco invasiva:**
  - Una entrada «Tiendas cerca» en el menú del residente, con las tiendas ordenadas por distancia y filtro por categoría.
  - Una sola tarjeta pequeña al final del inicio del residente, marcada «Publicidad», con tres tiendas que rotan cada día (orden determinista por fecha, sin preferencia por quien pague más). El residente la oculta con un toque y queda oculta en todos sus dispositivos.
  - **Nunca:** ventanas emergentes, notificaciones push o correos promocionales, ni publicidad en las pantallas de pagos, cartera, portería, asambleas, la consola del consejo, del auditor o del ADMIN.
- Solo la ven los residentes (propietarios, arrendatarios y familiares).
- El conjunto puede **bloquear una tienda** por la ventana de configuración, con aprobación del consejo; el motivo (quejas, convivencia) va en la solicitud de cambio.
- El conjunto también puede **apagar toda la publicidad de tiendas** (`comercio.tiendas_habilitadas`), con aprobación del consejo. Apagada, no hay entrada «Tiendas cerca», ni tarjeta «Publicidad», ni impresiones o clics para las tiendas en ese conjunto. Los emprendimientos no dependen de este interruptor.
- La tienda recibe del SUPER_ADMIN un resumen mensual de impresiones y clics de contacto por conjunto, solo con conteos agregados.

**Moderación:**

- Cualquier usuario del conjunto reporta una publicación con motivo. Al llegar a `reportes_para_pausar` reportes abiertos de usuarios distintos, la publicación se pausa en ese conjunto hasta que se atienda: el ADMIN atiende los de emprendimientos y el SUPER_ADMIN los de tiendas.
- Las categorías viven en una tabla que administra el SUPER_ADMIN; ninguna va en el código.
- Cada aprobación, rechazo, pausa, bloqueo y pago queda en `AuditLog`.

### 6.27 Integración abierta de domicilios

- tuCasa no recibe pedidos, ni pagos, ni muestra catálogos: eso lo hace la app de domicilios. El portal aporta la **entrada del domiciliario por portería** y la confirmación de que entró y salió.
- La integración es un **contrato abierto** que cualquier app de domicilios puede implementar; no está atada a ningún proveedor. El backend la expone con el puerto `ProveedorDomicilios` y un adaptador del contrato estándar; una app con su propia API se suma con otro adaptador sin tocar los módulos.
- **Alta del proveedor:** el SUPER_ADMIN lo registra con su URL de eventos; el secreto de firma va a Secrets Manager. Cada conjunto decide si lo acepta por la ventana de configuración, con aprobación del consejo.
- **Vinculación del residente:**
  1. El residente toca «Vincular» en tuCasa, acepta el consentimiento y recibe un código de un solo uso que vence en 10 minutos.
  2. Lo escribe en la app de domicilios, que lo canjea con una llamada firmada a tuCasa y recibe un `identificador_entrega` opaco.
  3. La app nunca recibe el número de la unidad, el nombre ni el teléfono del residente. El residente le da su dirección a la app directamente, como hoy.
  4. El residente desvincula cuando quiera, desde tuCasa; el identificador deja de servir de inmediato.
- **Eventos entrantes** (`POST /integraciones/domicilios/{proveedor}/eventos`): cuerpo firmado con HMAC-SHA256 y marca de tiempo (se rechaza si tiene más de 5 minutos), idempotentes por `evento_id`.
  - `pedido.en_camino`: identificador de entrega, referencia del pedido, comercio, nombre y documento del domiciliario, placa opcional y hora estimada de llegada. tuCasa crea el `DomicilioEsperado` para la unidad, vigente hasta la hora estimada más un margen configurable, y avisa al residente por push.
  - `pedido.cancelado`: el domicilio esperado pasa a CANCELADO. Si llega antes que `pedido.en_camino` (las colas no garantizan el orden), tuCasa recuerda la cancelación y el anuncio posterior se rechaza con `PEDIDO_CANCELADO`.
  - Reenviar `pedido.en_camino` con la misma referencia mientras el domicilio sigue esperado corrige el domiciliario, la placa, el comercio y la hora estimada; cuando ya entró, salió o se canceló responde `PEDIDO_REPETIDO`.
  - El cuerpo de una llamada firmada admite máximo 64 KB (`413 CUERPO_DEMASIADO_GRANDE`).
- **En portería:** el guarda ve el domicilio esperado (app, comercio y domiciliario), verifica la cédula física como siempre y registra la entrada con un toque: se crea el `RegistroAcceso` de tipo DOMICILIO con `metodo_validacion` = `DOMICILIO_ESPERADO`. Se mantiene la meta de 3 clics.
- **Eventos salientes:** al registrar la entrada y la salida, tuCasa envía `domicilio.ingreso` y `domicilio.salida` firmados a la URL del proveedor, desde una cola con reintentos (`EventoDomicilios`).
- **Sin integración:** el residente marca «Espero un domicilio» con la app o el comercio opcionales y una franja horaria; sirve con cualquier app. El guarda registra el nombre y el documento al llegar, y solo desde que empieza la franja.
- Los datos del domiciliario se anonimizan igual que los de los visitantes (`meses_retencion_visitantes`).

### 6.28 Página pública del conjunto

- Cada conjunto puede tener una página pública en el dominio principal de tuCasa: `https://<dominio>/c/<dirección-web>`. La sirve la misma aplicación de la página de venta, sin iniciar sesión.
- **Quién la edita:** solo el ADMIN. El consejo, los auditores y el revisor fiscal la consultan en el portal (`/pagina-publica`, grupo Administración).
- **Dirección web:** minúsculas sin tildes, números y guiones (3 a 60 caracteres), única entre todos los conjuntos (`409 DIRECCION_WEB_OCUPADA`). La primera vez se sugiere a partir del nombre del conjunto.
- **Ficha:** descripción, servicios y zonas comunes (máximo 30), correo y teléfono de contacto, y si se muestra la dirección del conjunto (con enlace al mapa). Para publicar se exige una descripción de al menos 40 caracteres y un medio de contacto.
- **Fotos:** hasta 12, JPEG o PNG, con descripción obligatoria (texto alternativo) y orden elegido por la administración. Se limpian de metadatos al subirlas, como las demás imágenes.
- **Empleos:** vacantes con cargo, tipo de contrato, salario opcional, fecha límite para recibir hojas de vida y cómo postularse. Una vacante cerrada no se edita; la página solo muestra las abiertas y vigentes. La plataforma no recibe hojas de vida: el aviso dice a dónde enviarlas.
- **Qué se ve fuera:** solo lo publicado. Si la página está retirada, el conjunto inactivo o la suscripción cancelada, la dirección responde 404 sin decir por qué. Nunca se publican datos de residentes.
- **Auditoría:** publicar o retirar la página y publicar o cerrar una vacante quedan en la bitácora.
- **Proveedores y licitaciones:** la página ofrece el registro de proveedores y muestra las licitaciones marcadas como públicas (sección 6.29).
- **Arriendos y ventas:** la página muestra los anuncios de los propietarios aprobados por la administración (sección 6.30).
- La sección planeada de reservas para externos llega en una fase siguiente.

### 6.29 Registro de proveedores y licitaciones

- **Registro público:** desde `/c/<dirección-web>/proveedores` un proveedor envía razón social, NIT (se valida el dígito de verificación si lo trae), contacto, correo, teléfono, servicios, el RUT en PDF y, opcional, la cámara de comercio. Debe autorizar el tratamiento de los datos. Solo se acepta si la página del conjunto está publicada.
  - Un NIT con un registro pendiente no se repite (`409 REGISTRO_PENDIENTE`) y un conjunto acepta como máximo 100 pendientes (`429 REGISTROS_SATURADOS`), para que nadie llene la bandeja.
  - La administración recibe un aviso. ADMIN aprueba o rechaza con motivo; el proveedor recibe el resultado por correo. Al aprobar, el proveedor queda en el listado del conjunto (si ya existía con ese NIT, se actualiza y se reactiva). CONSEJO, AUDITOR y REVISOR_FISCAL consultan los registros y sus documentos.
- **Licitación:** ADMIN la crea en borrador (título, qué se necesita, categoría de gasto, cierre entre 24 horas y 180 días, y si se muestra en la página pública), la abre e invita proveedores activos. Cada invitado recibe por correo un enlace propio (`/licitacion/:token`) para enviar su propuesta: valor, plazo, resumen y PDF. Puede reemplazarla antes del cierre, con un máximo de 20 versiones (la primera y 19 reemplazos).
  - **Propuestas selladas:** antes del cierre nadie del conjunto ve valores ni documentos; solo cuántas llegaron. El plazo se puede ampliar mientras siga abierta, nunca después del cierre.
  - **Adjudicación:** tras el cierre, ADMIN elige una propuesta. Si no es la de menor valor, explica por qué. Si llegaron menos propuestas que el mínimo y el valor elegido es igual o mayor al umbral de licitación, escribe una justificación que vota el consejo (sin el administrador que la creó ni el que adjudica), con la misma regla de los egresos: unanimidad por encima del umbral de unanimidad, mayoría en lo demás. Si el consejo la rechaza, la licitación vuelve a abierta (cerrada) para elegir otra o declararla desierta.
  - **Término:** ADMIN puede cancelarla en borrador o mientras sigue abierta antes del cierre, o declararla desierta después del cierre, siempre con motivo. Una licitación ya cerrada no se cancela (`409 LICITACION_CERRADA`): se adjudica o se declara desierta, así su resultado queda en la página pública.
  - **Avisos:** cuando llega una propuesta, la administración recibe solo cuántas van, sin el nombre del proveedor.
- **Configuración (sección Egresos, con aprobación del consejo):** `egresos.licitacion_min_propuestas` (1 a 10; por defecto 3) y `egresos.umbral_licitacion` (por defecto igual al umbral de unanimidad del conjunto).
- **Página pública:** muestra las licitaciones públicas abiertas o en evaluación y el resultado de las adjudicadas (proveedor, valor y número de propuestas) o desiertas (motivo). Nunca muestra los valores de las demás propuestas.
- **Auditoría:** registro, aprobación y rechazo de proveedores; creación, apertura, ampliación, invitación, propuesta recibida (sin el valor), adjudicación, justificación, votos y término de la licitación.

### 6.30 Unidades en arriendo y en venta

- **Quién publica:** solo el propietario activo de la unidad, desde «Arrendar o vender» (`/mis-anuncios`, grupo Mi hogar). Arrendatarios y familiares no ven la opción. Cada unidad tiene como máximo un anuncio vigente (por revisar o publicado) de arriendo y otro de venta (`409 ANUNCIO_VIGENTE`).
- **Datos:** título, descripción, precio (canon mensual o precio de venta), área, habitaciones, baños y parqueaderos opcionales, nombre de contacto y al menos un teléfono o correo. Hasta 8 fotos JPEG o PNG con descripción; se limpian de metadatos al subirlas.
- **Revisión:** todo anuncio nuevo queda por revisar y la administración recibe un aviso. ADMIN lo aprueba (queda publicado 90 días) o lo rechaza con un motivo que le llega al propietario. Cualquier cambio del propietario (datos, fotos nuevas o fotos quitadas) lo devuelve a revisión y lo saca de la página hasta que se apruebe de nuevo. CONSEJO, AUDITOR y REVISOR_FISCAL lo consultan en la pestaña «Arriendos y ventas» de la página pública del portal.
- **Vigencia:** el propietario renueva un anuncio publicado por otros 90 días; si ya venció, renovarlo lo devuelve a revisión (en el portal se ve como «Vencido»). Lo retira cuando quiera; la administración también lo puede retirar, con un motivo que se le avisa al propietario. Un anuncio retirado no se edita.
- **Qué se ve fuera:** solo los aprobados y sin vencer, mientras quien lo publicó siga siendo propietario activo de la unidad (con las fechas de su membresía).
- **Cambio de propietario:** ADMIN no puede aprobar el anuncio de quien ya no es propietario (`409 AUTOR_NO_PROPIETARIO`). Cuando el nuevo propietario publica, los anuncios vigentes del anterior en esa unidad y tipo quedan retirados.
- **Supresión de datos:** si el titular pide suprimir sus datos, sus anuncios y sus fotos se borran, y la exportación de sus datos los incluye. Se muestran el tipo de unidad, los datos del anuncio, las fotos y el contacto que escribió el propietario; nunca la torre, el número de la unidad ni el nombre de quien lo publicó.
- **Auditoría:** creación, edición, aprobación, rechazo, renovación y retiro del anuncio.


### 6.31 Reservas de zonas comunes y parqueaderos para externos

- **Qué se ofrece:** las zonas comunes marcadas «Se alquila a externos» (con su valor para externos; las zonas esenciales no se pueden ofrecer) y las celdas de visitantes marcadas como reservables por externos, que se piden por días con un valor por día. La oferta solo aparece si la página del conjunto está publicada y el conjunto recibe pagos por Wompi o Bre-B (`404 SIN_RESERVAS_EXTERNAS` si no).
- **Configuración:** `zonas.horas_pago_externo` (1 a 168; por defecto 24) en la sección Zonas, y `parqueaderos.valor_dia_externo` y `parqueaderos.max_dias_externo` en Parqueaderos.
- **Solicitud:** desde `/c/<dirección-web>/reservas` el externo elige el espacio, la fecha y la franja (o los días y la placa, para una celda), ve la ocupación y el valor, escribe sus datos y acepta la política de datos y las reglas del conjunto. Recibe por correo un enlace propio (`/reserva-externa/:token`).
  - Una franja no se cruza con reservas de residentes ni de otros externos (`409 FRANJA_OCUPADA`); una celda se pide con hasta 90 días de anticipación.
  - Cada correo tiene como máximo 3 solicitudes abiertas y cada conjunto 50 (`429 DEMASIADAS_SOLICITUDES`).
- **Aprobación y pago:** ADMIN aprueba o rechaza con motivo desde «Reservas de externos» (`/reservas-externas`, grupo Operación). Una reserva sin costo queda confirmada al aprobarla; si tiene valor, queda pendiente de pago por las horas configuradas.
  - El externo paga con Wompi desde su enlace o reporta una transferencia Bre-B con su referencia, que ADMIN marca como recibida o no encontrada.
  - Al confirmarse el pago, la reserva queda confirmada y el ingreso entra en la contabilidad (origen «Reserva de externo»). Si el conjunto factura electrónicamente las zonas comunes o el parqueadero (sección 6.22), la tarea de facturación emite la factura a nombre del externo con los datos que dio; si no, queda como ingreso sin factura.
  - La referencia de una transferencia se guarda solo con letras y números en mayúscula, y no puede repetir la de otra reserva ni la de un pago de parqueadero del conjunto (`409 REFERENCIA_REPETIDA`).
  - Una tarea programada concilia los pagos de Wompi sin confirmar y vence las reservas sin pagar. Si el banco confirma tarde el pago de una reserva vencida y la franja sigue libre, la reserva se recupera; si no, la administración recibe un aviso para devolver el dinero.
- **Cancelación:** el externo puede cancelar su reserva antes de que empiece, mientras no la haya pagado ni haya reportado un pago; ADMIN también, con motivo que se le avisa por correo. Si la reserva estaba pagada, la devolución es total y la factura se anula (o no se emite). Si hay una transferencia por revisar, ADMIN la revisa antes de cancelar (`409 PAGO_EN_REVISION`).
- **Portería:** ADMIN y GUARD ven las reservas confirmadas del día; portería ve el nombre, el documento y la placa del externo, pero no su correo ni su teléfono. Una celda reservada aparece como RESERVADA en el mapa, y un visitante que entra antes de una reserva de externo en esa celda tiene salida prevista hasta la medianoche.
- **Datos personales:** los datos del externo se anonimizan con los de los visitantes, cumplido el plazo de retención, en cualquier estado de la reserva.
- **Abuso:** el WAF de la página de venta y del portal admite como máximo 20 envíos cada 5 minutos por IP a los formularios públicos (`POST /api/v1/publico/*`).
- **Auditoría:** aprobación, rechazo y cancelación por la administración, y revisión de cada transferencia.

### 6.32 Vehículos con documentos y aprobación de la administración

- **Qué se pide:** ADMIN define en «Vehículos y mascotas» la lista de documentos que se piden por tipo de vehículo (carro, moto o bicicleta), por ejemplo licencia de tránsito o SOAT. Cada documento puede pedir fecha de vencimiento. No se repite un nombre en el mismo tipo (`422 REQUISITO_REPETIDO`). Dejar de pedir un documento no cambia los vehículos ya aprobados.
- **Quién sube:** quien vive en la unidad (o ADMIN) abre «Documentos» en el vehículo y sube uno o varios archivos (PDF o foto) por documento, hasta 20 por vehículo (`422 DEMASIADOS_DOCUMENTOS`). Un documento que vence exige la fecha (`422 VENCIMIENTO_REQUERIDO`) y no se acepta vencido (`422 DOCUMENTO_VENCIDO`). Los archivos van al bucket privado y se descargan con URL firmada.
- **Estados:** todo vehículo nuevo queda «Por revisar». ADMIN lo aprueba solo cuando cada documento pedido tiene al menos un archivo vigente (`422 DOCUMENTOS_INCOMPLETOS`), o lo rechaza con un motivo que ve el residente. Cambiar la placa o el tipo, o subir o quitar un documento, devuelve un vehículo aprobado o rechazado a «Por revisar».
- **Avisos:** quienes tienen membresía en la unidad reciben un aviso al aprobarse o rechazarse el vehículo, con enlace al detalle de la unidad.
- **Pantallas:** en el detalle de la unidad cada vehículo muestra su estado y el botón «Documentos». En «Vehículos y mascotas», ADMIN filtra por estado y revisa desde la tabla. Portería ve la placa y el estado, pero no los documentos.
- **Auditoría:** creación, cambio y retiro de documentos pedidos, y aprobación y rechazo de cada vehículo.

### 6.33 Sorteo de parqueaderos por vehículo

- **Cupos por tipo:** en Configuración → Parqueaderos, la administración propone cuántos vehículos de cada tipo inscribe cada unidad (`cupo_sorteo_carro`, `cupo_sorteo_moto`, `cupo_sorteo_bicicleta`, de 0 a 10; 1 por defecto). Con 0 ese tipo no participa. En operación el cambio lo aprueba el consejo, como cualquier parámetro.
- **Morosos:** `excluir_morosos_sorteo` (apagado por defecto) es una regla automática que activa o desactiva el consejo: si está activa, quedan fuera los vehículos de unidades con cuotas vencidas sin pagar. No hay excepciones manuales.
- **Inscripción:** quien vive en la unidad (o ADMIN) activa «En el sorteo» en cada vehículo que pide celda (`PUT /vehiculos/{id}/solicitud-parqueadero`). Se rechaza si el conjunto no tiene parqueaderos (`422 SIN_PARQUEADEROS`) o si el tipo no participa o la unidad ya llenó su cupo (`422 CUPO_SORTEO`). Cambiar el tipo del vehículo lo saca del sorteo. Inscribir y retirar quedan en `AuditLog`.
- **Lista automática:** el ADMIN solo elige las celdas comunales y la vigencia. El sistema arma los participantes (`GET /parqueaderos/sorteos/inscritos`) y muestra a cada inscrito con «Entra» o el motivo por el que queda fuera, en este orden: supera el cupo (si el cupo bajó después de inscribir, quedan fuera los vehículos registrados más recientemente), documentos por revisar, vehículo rechazado, documentos incompletos o vencidos (con los nombres que faltan) y saldo vencido. Solo cuentan los vehículos del tipo de las celdas elegidas. Sin participantes no se publica (`422 SIN_PARTICIPANTES`).
- **Algoritmo:** `python-random-mt19937-shuffle-por-tipo-v1`. Se ordenan los vehículos por id, se barajan con `random.Random(semilla)` y cada celda, en el orden de la lista, toma el primer vehículo barajado de su mismo tipo que siga libre. Un vehículo obtiene a lo sumo una celda. El compromiso guarda el algoritmo, los vehículos con su unidad y tipo, y el tipo de cada celda, así la verificación repite el sorteo con los mismos datos. Los sorteos anteriores por vivienda siguen verificables con su algoritmo.
- **Resultado:** la asignación queda a nombre de la unidad y del vehículo. Cada unidad recibe un aviso con la placa y la celda de cada vehículo que obtuvo celda. En la publicación del sorteo se ve «Torre · Tipo» y la celda, no la placa.
---

## 7. Arquitectura y estructura del proyecto

Monorepo con dos aplicaciones independientes:

```
admin-tu-casa/
├── frontend/                 # Angular
├── backend/                  # FastAPI
├── infra/                    # CloudFormation: plantillas por stack + parámetros por ambiente
├── .github/workflows/        # CI/CD hacia AWS
├── docker-compose.yml        # Entorno local: PostgreSQL, LocalStack (S3), API y frontend
└── README.md
```

### 7.1 Backend (FastAPI)

```
backend/
├── pyproject.toml                    # Dependencias con uv
├── migrations/                       # 0001_nucleo.sql, 0002_..., una por fase o cambio
├── app/
│   ├── main.py                       # Fábrica de la app FastAPI: CORS, routers, manejo de errores
│   ├── cli.py                        # Operación: migrar, crear el primer SUPER_ADMIN
│   ├── core/
│   │   ├── config.py                 # Settings (pydantic-settings); falla al arrancar si falta una variable
│   │   └── errores.py                # Errores de dominio con código y su estado HTTP
│   ├── domain/                       # Entidades (dataclasses), enums y puertos (Protocol): repositorios, proveedor de identidad, verificador de tokens
│   ├── application/                  # Casos de uso: dependen solo de los puertos del dominio
│   ├── infrastructure/
│   │   ├── db/                       # Pool de conexiones, unidad de trabajo y ejecutor de migraciones
│   │   ├── repositories/             # Implementaciones en PostgreSQL con SQL explícito
│   │   └── cognito/                  # Verificador de JWT (JWKS) y proveedor de identidad (boto3)
│   ├── api/
│   │   ├── deps.py                   # Composición de dependencias, usuario actual, contexto de conjunto, roles, Habeas Data, MFA
│   │   ├── schemas/                  # Esquemas Pydantic de entrada y salida (JSON en camelCase)
│   │   └── v1/                       # Routers por módulo (los de fases siguientes se agregan aquí)
│   ├── worker/                       # Consumidor de SQS: PDFs, correos y eventos de SES (Fase 5)
│   └── templates/pdf/                # Plantillas Jinja2 de los PDFs (Fase 5)
└── tests/
    ├── unit/                         # Reglas de dominio y casos de uso
    └── api/                          # Endpoints contra PostgreSQL real, incluido el aislamiento multi-tenant
```

Los módulos de las fases siguientes (portería, parqueaderos, cartera, etc.) siguen la misma división: casos de uso en `application/`, puertos en `domain/`, SQL en `infrastructure/repositories/` y routers en `api/v1/`.

**Patrones del backend:**

- **Principios SOLID:** los routers solo validan (Pydantic), autorizan (dependencias) y delegan en un caso de uso; cada caso de uso tiene una responsabilidad y depende de **puertos** (`Protocol`), no de PostgreSQL ni de Cognito; las implementaciones se inyectan en `api/deps.py`.
- **Sin ORM:** SQL explícito y siempre parametrizado (nunca se arma SQL concatenando valores).
- Toda mutación ocurre en una sola transacción de la **unidad de trabajo** de la petición; las mutaciones financieras, además, con bloqueo de filas (`SELECT … FOR UPDATE`).
- Errores de negocio como excepciones de dominio con código (`HABEAS_DATA_REQUERIDO`, `UNIDAD_EN_MORA`, `QR_EXPIRADO`…) traducidas a respuestas HTTP consistentes.

### 7.2 Frontend (Angular)

```
frontend/
├── angular.json
├── src/
│   ├── app/
│   │   ├── app.config.ts                    # provideRouter, provideHttpClient, interceptores, zoneless
│   │   ├── app.routes.ts                    # Rutas con lazy loading por rol
│   │   ├── core/
│   │   │   ├── api/                         # Cliente generado desde OpenAPI (no editar a mano)
│   │   │   ├── auth/                        # Configuración de Amplify Auth, AuthService (signals), manejo de retos
│   │   │   ├── tenant/                      # Conjunto activo (signal) + selector
│   │   │   ├── interceptors/                # Bearer token, X-Conjunto-Id, manejo de errores
│   │   │   └── guards/                      # authGuard, roleGuard, habeasDataGuard
│   │   ├── shared/                          # Componentes UI, pipes (moneda COP, fechas), directivas
│   │   ├── layout/                          # Shell con sidebar según rol
│   │   └── features/
│   │       ├── auth/                        # login, nueva contraseña, MFA, recuperación, habeas data, sin acceso
│   │       ├── cuenta/                      # perfil, seguridad (cambio de contraseña, MFA, sesiones)
│   │       ├── plataforma/                  # SUPER_ADMIN: conjuntos, administradores y consejeros (con acta)
│   │       ├── consejo/                     # CONSEJO: solicitudes por aprobar, recaudo, conciliación, informes
│   │       ├── auditoria/                   # AUDITOR: consultas financieras, hallazgos, alertas, registro de accesos
│   │       ├── admin/
│   │       │   ├── dashboard/               # KPIs: % recaudo, morosos, PQRS abiertas, accesos hoy
│   │       │   ├── unidades/                # Torres, unidades, coeficientes, residentes, Excel
│   │       │   ├── configuracion/           # Ventana de configuración por secciones (menú lateral), borradores, envío a aprobación, historial
│   │       │   ├── usuarios/                # Invitar, reenviar, restablecer contraseña/MFA, desactivar (también como pestaña de configuración)
│   │       │   ├── cartera/                 # Generación masiva y conciliación
│   │       │   ├── comunicados/
│   │       │   ├── documentos/
│   │       │   ├── parqueaderos/            # Celdas, modalidad, asignaciones, sorteo, reglas, tarifas, Wompi, recaudo y reportes
│   │       │   ├── zonas-comunes/
│   │       │   └── pqrs/
│   │       ├── porteria/
│   │       │   ├── inicio/                  # Escanear QR / registrar visita / paquetes
│   │       │   ├── parqueaderos/            # Mapa en tiempo real, asignar visitante, alertas, cobro a la salida, turno de caja
│   │       │   ├── correspondencia/
│   │       │   └── minuta/
│   │       └── residente/
│   │           ├── inicio/                  # Estado de cuenta, paquetes, avisos
│   │           ├── accesos/                 # QR de invitados + historial
│   │           ├── pagos/
│   │           ├── parqueadero/             # Mi celda: prestar, "voy llegando", salí/llegué, pagar parqueadero del visitante
│   │           ├── reservas/
│   │           ├── transparencia/           # Informes para propietarios
│   │           ├── ocupantes/               # Propietario: arrendatarios y familiares; arrendatario: familiares
│   │           ├── documentos/
│   │           └── pqrs/
│   └── environments/
└── e2e/                                     # Playwright
```

### 7.3 Rutas del frontend

| Ruta | Rol | Contenido |
|---|---|---|
| `/auth/**` | Público | Login, nueva contraseña, MFA, recuperación (detalle en la [sección 4.1](#41-autenticación-con-amazon-cognito)) |
| `/habeas-data` | Autenticado | Consentimiento obligatorio |
| `/sin-acceso` | Autenticado | El usuario no tiene membresías activas |
| `/cuenta/**` | Autenticado | Perfil, seguridad, notificaciones y «Mis datos» (copia de los datos y solicitudes del titular) |
| `/solicitudes-titular/**` | ADMIN | Solicitudes de los titulares ante el conjunto, con alerta de vencimiento |
| `/` | Autenticado | Redirección según el rol en el conjunto activo |
| `/admin/**` | ADMIN | Dashboard, unidades, usuarios, parqueaderos, cartera, certificados, trasteos, convivencia, mantenimientos y pólizas, contabilidad, comunicados, documentos, zonas comunes, PQRS |
| `/pagina-publica` | ADMIN (edita); CONSEJO, AUDITOR y REVISOR_FISCAL (consultan) | Página pública del conjunto: ficha, fotos, empleos y revisión de arriendos y ventas |
| `/mis-anuncios` | RESIDENT propietario | Anuncios de arriendo y venta de sus unidades |
| `/c/:direccion` (página de venta) | Público | Página pública de un conjunto |
| `/c/:direccion/proveedores` (página de venta) | Público | Registro de proveedores del conjunto |
| `/licitaciones/**` | ADMIN (gestiona); CONSEJO (vota la justificación); AUDITOR y REVISOR_FISCAL (consultan) | Licitaciones y registros de proveedores |
| `/licitacion/:token` | Público (enlace de invitación) | Propuesta del proveedor invitado |
| `/verificar/:codigo` | Público | Verificación de un paz y salvo o certificado de deuda (sin montos) |
| `/revisoria/**` | REVISOR_FISCAL | Lo mismo que `/auditoria/**`, más exportaciones contables |
| `/porteria/**` | GUARD | Inicio rápido, llamada al residente, parqueaderos en tiempo real, correspondencia, trasteos del día, minuta |
| `/residente/**` | RESIDENT | Inicio, accesos, mi parqueadero, pagos, paz y salvo, trasteos, mascotas, procesos de convivencia de su unidad, reservas, documentos, PQRS, ocupantes de la unidad y transparencia (las opciones dependen de si es propietario, arrendatario o familiar) |
| `/admin/configuracion` | ADMIN | Ventana de configuración: todos los parámetros y usuarios del conjunto |
| `/auditoria/**` | AUDITOR | Información financiera y de control en lectura, hallazgos, alertas, señales de IA (si está habilitada) e informe de cierre del turno |
| `/consejo/**` | CONSEJO | Solicitudes de cambio por aprobar, configuración en modo lectura, recaudo, conciliación e informes |
| `/plataforma/**` | SUPER_ADMIN | Primeros pasos de la plataforma, conjuntos, administradores, tarifa base, condiciones negociadas, suscripciones, facturas y solicitudes de los titulares ante tuCasa |

### 7.4 Flujo de contrato API → frontend

1. FastAPI publica `/openapi.json`.
2. Un script (`npm run api:generate`) genera el cliente TypeScript en `frontend/src/app/core/api/`.
3. Si el contrato cambia, el frontend deja de compilar hasta ajustarse: los tipos nunca se desincronizan.

---

## 8. Plan de construcción por fases

Cada fase cierra con el frontend compilando (`ng build`), el backend pasando `ruff`, `mypy` y `pytest`, y las pruebas de la fase en verde.

### Fase 1 — Cimientos, base de datos y multi-tenancy

- [x] Monorepo con `docker-compose.yml` (PostgreSQL + almacenamiento S3 local; hoy LocalStack, con API y frontend).
- [x] `infra/` (CloudFormation) para `dev`: stacks `network`, `data`, `compute`, `edge` (VPC, RDS, S3, ECR, ECS Fargate + ALB, CloudFront, Secrets Manager, WAF y Route 53/ACM) y `cfn-lint` en CI.
- [x] Stack `identity`: User Pool de Cognito (plan Essentials) para `dev` (sin Managed Login, auto-registro deshabilitado, política de contraseñas, prevención de enumeración, MFA TOTP, grupo `super-admin`, app client SRP), SES y Lambda *Custom Message* con las plantillas de tuCasa.
- [x] Backend: proyecto FastAPI con uv, configuración, psycopg async sin ORM, ejecutor de migraciones SQL, ruff, mypy y pytest.
- [x] Migración del núcleo (usuarios, políticas de datos, conjuntos, unidades, membresías, auditoría, consecutivos) con índices, restricciones y llaves compuestas por conjunto. Las demás tablas llegan con su fase.
- [x] Validación de JWT de Cognito, `get_current_user`, `get_tenant_context` y `require_roles`, con pruebas que usan tokens firmados localmente.
- [x] `identity_service.py` (invitar, reenviar, restablecer contraseña y MFA, deshabilitar y desloguear usuarios en Cognito).
- [x] Endpoint y bloqueo de Habeas Data (`403 HABEAS_DATA_REQUERIDO`).
- [x] Comando de operación `crear-super-admin` (correo y nombre reales, dados por quien opera): crea el usuario en Cognito, lo agrega al grupo `super-admin` y lo registra en la base de datos. **No hay datos semilla ni de demostración.**
- [x] Publicación de la política de tratamiento de datos por el SUPER_ADMIN (texto real, versionado); sin política publicada, nadie pasa del consentimiento.
- [x] Plataforma (API): crear conjuntos e invitar a su primer administrador.
- [x] Frontend: proyecto Angular (standalone, zoneless, strict) con Angular Material (tema de tuCasa), Tailwind, ESLint y Vitest.
- [x] Integración con Cognito (`aws-amplify/auth`) y `AuthService` que encadena los retos.
- [x] Pantallas propias de identidad: login, nueva contraseña (primer ingreso), configurar y verificar MFA, recuperar contraseña (solicitar y confirmar), invitación vencida y cierre de sesión.
- [x] Mi cuenta: perfil (con cambio de email verificado), seguridad (cambio de contraseña, activar/desactivar MFA, cerrar sesión en todos los dispositivos).
- [x] Generación del cliente desde OpenAPI, interceptores (Bearer token, `X-Conjunto-Id`, errores) y guards.
- [x] Pantalla de Habeas Data, selector de conjunto y shell con sidebar según rol.
- [x] Prueba de aislamiento en el API: un residente no accede a datos de otra unidad ni de otro conjunto.
- [x] CI/CD con GitHub Actions: pruebas en cada PR y despliegue automático a `dev` (backend a ECS, frontend a S3 + CloudFront).

### Fase 2 — Censo y administración de unidades

- [x] API y pantallas de CRUD de torres y unidades, edición de coeficientes.
- [x] Indicador visual de la suma de coeficientes (100 %) con alerta de desfase.
- [x] Importación de unidades desde una plantilla de Excel (o CSV) con vista previa y validación fila a fila.
- [x] Pantalla de usuarios del conjunto: invitar propietarios, arrendatarios, familiares y guardas (`AdminCreateUser`), ver el estado de cada cuenta, reenviar invitación, forzar restablecimiento de contraseña, restablecer MFA y desactivar o reactivar con revocación de sesiones.
- [x] Pantalla de plataforma (SUPER_ADMIN): crear conjuntos, invitar a sus administradores y registrar a los consejeros con su acta.
- [x] Rol CONSEJO y motor de configuración: ventana de configuración por pestañas (datos generales, coeficientes, usuarios y roles, historial), borradores, solicitudes de cambio con aprobación unánime del consejo, recordatorios, vencimiento y aplicación atómica.
- [x] Etapas del conjunto: configuración inicial sin aprobaciones y paso a operación con aprobación unánime de la configuración inicial.
- [x] Vista del consejo: solicitudes por aprobar con el antes y el después, y configuración en modo lectura.
- [x] Tipos de residente: propietario residente y no residente, arrendatario con periodo de arriendo y familiar ligado a un hogar; permisos según el tipo.
- [x] Gestión de ocupantes por el propietario (arrendatarios y familiares) y por el arrendatario (familiares), con aviso al ADMIN y cierre de acceso al terminar el arriendo.
- [x] Gestión de vehículos y mascotas por unidad, con carné de vacunas, póliza de razas potencialmente peligrosas y recordatorios de vencimiento.
- [x] Documentos de vehículos por tipo definidos por la administración, carga por quien vive en la unidad y aprobación o rechazo con motivo (sección 6.32).
- [x] Sorteo de parqueaderos por vehículo con cupo por tipo, lista automática con el motivo de cada exclusión y regla de morosos que activa el consejo (sección 6.33).
- [x] Rol REVISOR_FISCAL registrado por el SUPER_ADMIN con acta.
- [x] Repositorio documental (`DocumentoPH`) con subida de PDFs y visibilidad para residentes.

### Fase 3 — Portería y control de acceso (prioridad operativa)

- [x] Residente: registrar la visita (nombre, documento, placa opcional, fecha y franja horaria), ver el QR (`angularx-qrcode`), compartirlo por WhatsApp y consultar el historial.
- [x] Portería (optimizada para tablet, PWA):
  - [x] Buscador instantáneo por torre y apartamento o por placa.
  - [x] Validación de visitas con QR (cámara con `@zxing/ngx-scanner` y lector físico tipo teclado), código corto, número de documento o búsqueda por unidad, con verificación obligatoria de la cédula física.
  - [x] Aprobación en el momento: notificación al residente con Aprobar/Rechazar, tiempo de espera configurable y registro por protocolo del conjunto.
  - [x] Registro manual de visita, domicilio o proveedor, y marcación de salida.
  - [x] Registro rápido de paquetes y domicilios (3 clics o menos) con foto opcional y notificación.
  - [x] Inventario de correspondencia pendiente y entrega.
  - [x] Minuta digital con filtros por fecha y categoría.
- [x] `NotificationService` con correo (SES) y **Web Push** desde esta fase (es el canal principal de avisos), con respaldo por correo si el usuario no tiene push activo e interfaz de WhatsApp sin proveedor.
- [x] Guía de instalación de la PWA y activación de push en el primer ingreso (Android y iPhone).
- [x] Llamada de audio de portería al residente por la app (Chime SDK), con registro de la llamada.
- [x] Trasteos: solicitud del residente, aprobación según la configuración, lista del día en portería, registro del personal y novedades.
- [x] Esquemas de salida para GUARD con datos sensibles enmascarados.
- [x] Límite de intentos de códigos cortos, aviso de privacidad en portería y cron de anonimización de visitantes.

### Fase 4 — Parqueaderos

- [x] Pestaña de parqueaderos en la ventana de configuración (sujeta a aprobación del consejo): modalidad (privado, comunal, mixto), celdas (manual o desde la plantilla de Excel), categorías y reglas (horas máximas de visitante, préstamo permitido, vigencia del aviso de llegada).
- [x] Asignación de celdas a viviendas (propiedad o asignación manual) y sorteo auditable de celdas comunales.
- [x] Infraestructura de tiempo real: SSE con `LISTEN/NOTIFY` (Web Push ya existe desde la Fase 3).
- [x] Portería: mapa de celdas en tiempo real con colores por estado, asignación de visitante en un toque desde la validación, reasignación, registro de entradas y salidas de vehículos de residentes y alertas de tiempo excedido.
- [x] Residente: "Mi parqueadero" con estado, préstamo de la celda por horas, botón "Voy llegando", "Salí/Llegué" y dónde quedó su visitante.
- [x] Flujo completo de "Voy llegando" con celda ocupada: alerta prioritaria en portería, aviso al anfitrión, reasignación y confirmación al residente.
- [x] Reporte de ocupación para la administración (uso por hora, tiempos excedidos, celdas más usadas).
- [x] Cobro de parqueadero: configuración por conjunto (minutos gratis, inicio del cobro, valor por hora por tipo de vehículo, unidad de cobro, tope diario, métodos), cálculo y valor acumulado en vivo en el mapa.
- [x] Pestaña de recaudo en la ventana de configuración (`ConfiguracionRecaudo`), sujeta a aprobación del consejo.
- [x] Integración con Wompi: llaves por conjunto en Secrets Manager, cobro Nequi, enlace de pago con QR (Bre-B y otros métodos), webhook con verificación de firma e idempotencia, modo pruebas y producción.
- [x] Salida con cobro: efectivo, Wompi, llave Bre-B (por conciliar), cargo a la unidad o exoneración autorizada; comprobante digital; pago del anfitrión desde su app.
- [x] Turnos de caja de los guardas y reporte de recaudo exportable.

**Notas de implementación de la Fase 4:**

- **Estado `RESERVADA`:** se agregó al mapa para distinguir la celda asignada vacía (que portería no puede usar) de la celda realmente libre.
- **Sugerencias para visitantes:** primero las celdas de movilidad reducida si el visitante lo pide, luego las de visitantes, las prestadas y por último las comunales sin asignar.
- **Tipos de vehículo sin tarifa activa no pagan:** el cobro se calcula solo si el conjunto activó el cobro y existe una tarifa activa para ese tipo de vehículo. Con valor cero el cobro queda `PAGADO` para dejar registro.
- **Salida en dos momentos:** la salida del guarda liquida el cobro y, si queda saldo, el visitante espera en la portería; al saldarse (efectivo, llave Bre-B, cargo a la unidad, exoneración o aprobación de Wompi) la ocupación y el ingreso se cierran solos. Si el anfitrión paga desde la app, el cobro se liquida en ese momento y el visitante sigue adentro; cuando el guarda registra la salida, sale de inmediato si no hay diferencia o, si se quedó más tiempo, paga la diferencia en un cobro complementario. Solo se puede volver a liquidar un cobro pendiente sin pagos en curso.
- **Llave Bre-B:** la transferencia registrada por el guarda salda el cobro y deja el pago `POR_CONCILIAR` hasta cruzarlo con el extracto (Fase 5).
- **Cargo a la unidad:** queda en `CARGADO_A_UNIDAD` sin cuenta de cobro asociada hasta la Fase 5, que lo sumará a la siguiente cuenta de cobro.
- **Wompi:** las llaves de cada conjunto viven en Secrets Manager (un secreto nuevo por cada cambio aprobado) y la base guarda solo su referencia y una pista. Nequi exige un correo del pagador: se usa el correo de la administración del conjunto. El webhook verifica la firma, descarta repetidos y confirma consultando la transacción. Los formatos del API (firma de integridad del checkout, checksum de eventos, campos de la transacción) siguen la documentación pública de Wompi y **deben validarse en modo pruebas** con la cuenta sandbox de cada conjunto antes de pasar a producción.
- **Turnos de caja:** el efectivo solo se recibe con turno abierto; al cerrar, la diferencia entre lo esperado y lo entregado exige observación y queda en la auditoría; otra persona (la administración u otro guarda) confirma la recepción.
- **Retención:** las placas de visitantes en ocupaciones y cobros se anonimizan con el mismo plazo de retención de portería, y los correos de respaldo de los avisos de parqueadero que llevan la placa (`VISITANTE_PARQUEADO`, `VISITANTE_REASIGNADO`, `RESIDENTE_EN_CAMINO`, `TIEMPO_EXCEDIDO`, `CARGO_PARQUEADERO`) se purgan con el mismo plazo.
- **Tiempo real:** cada evento solo lleva el tipo; la pantalla vuelve a pedir sus datos con sus permisos. El flujo se cierra cada 15 minutos para que el cliente se reconecte con un token vigente. La suscripción se registra antes de responder, así que cuando el cliente recibe los encabezados (y el comentario `: conectado`) ya no se pierde ningún evento y puede resincronizarse sin carreras.
- **Facturación electrónica (P5):** pendiente del concepto del contador; el cobro de parqueadero no emite factura en esta fase.

### Fase 5 — Cartera y recaudo

- [x] Pestaña de cartera en la ventana de configuración (sujeta a aprobación del consejo): conceptos de cobro, tasa de mora con historial de vigencias y día límite de pago.
- [x] `cartera_service.py`: facturación mensual idempotente, distribución por mayor residuo e intereses de mora.
- [x] Fondo de imprevistos: concepto automático (mínimo 1 %), movimientos del fondo y uso con acta.
- [x] Tasa de referencia mensual (carga automática con respaldo manual del SUPER_ADMIN) y tope de mora aplicado en la configuración y en la liquidación.
- [x] Referencia de pago por unidad, lectores de extracto y de recaudo de Bancolombia y Davivienda, CSV genérico y conciliación automática por referencia.
- [x] Paz y salvo y certificado de deuda: cálculo, aprobación del ADMIN con MFA, PDF con QR, página pública de verificación y anulación automática.
- [x] Endpoints de cron para generación de cartera y recálculo diario de mora, programados con EventBridge Scheduler.
- [x] Stack `messaging` (SQS, SNS de eventos de SES) y servicio `worker` en ECS.
- [x] `pdf_service` y `documentos_service`: plantillas de cuenta de cobro y recibo de pago, guardado en S3 con hash, envío por SES con adjunto y registro de `EnvioCorreo`.
- [x] Seguimiento de entregas y rebotes, y reenvío de documentos desde la administración.
- [x] Residente: listado y detalle de cuentas de cobro con descarga del PDF, y subida de comprobante.
- [x] Admin: bandeja de conciliación para aprobar o rechazar, con imputación atómica (intereses → capital, más antigua primero) y `AuditLog`.
- [x] Pago de cuotas en línea por Wompi (reutiliza la integración de la Fase 4): checkout desde la app del residente, aprobación e imputación automáticas por webhook y recibo PDF.
- [x] Pago de cuotas por llave Bre-B del conjunto: datos aprobados por el consejo, registro del pago por el residente con referencia.
- [x] Importación del extracto bancario (CSV/Excel) y conciliación asistida de pagos por llave, transferencia y comprobante.
- [x] Informe mensual de recaudo en PDF enviado automáticamente al consejo, y pantallas de consulta del consejo.
- [x] Inclusión de cargos de parqueadero en la cuenta de cobro de la unidad.

**Notas de implementación de la Fase 5:**

- **Nombres de los módulos:** la lógica vive en `application/cartera.py` (facturación, mora, fondo, indicadores), `pagos_cuota.py`, `extractos.py` con `lectores_extracto.py`, `certificados.py`, `documentos_pdf.py` y `eventos_correo.py`; el generador de PDF (WeasyPrint + Jinja2 + QR) está en `infrastructure/pdf/`.
- **Tareas programadas:** la tasa de referencia, la liquidación diaria de mora, la facturación automática, la conciliación de Wompi y el informe mensual corren en las tareas periódicas que ya dispara EventBridge Scheduler. Para operación manual: `python -m app.cli generar-cartera --conjunto <id> --periodo AAAA-MM` y `python -m app.cli recalcular-mora`.
- **Tasa de referencia:** la carga automática usa una fuente HTTP configurable (`TASA_REFERENCIA_URL` y los nombres de sus campos). Sin fuente configurada, el SUPER_ADMIN recibe una alerta diaria y registra la tasa en *Plataforma → Tasas de referencia*. Sin tasa vigente no se liquidan intereses.
- **Imputación:** intereses primero y luego capital, de la cuenta más antigua a la más reciente; un pago de hoy cubre los intereses causados hasta ayer. La aprobación y el número de recibo se asignan en la misma sentencia.
- **Documentos y correo:** los trabajos de PDF se guardan en una bandeja de salida (`trabajos_documento`). Con SQS configurado se publican en la cola y los procesa el `worker`; sin SQS (desarrollo) los procesa el propio API en segundo plano. Las entregas, rebotes y quejas llegan de SES → SNS → SQS y quedan en cada envío.
- **Medios de pago del residente:** `GET /cartera/medios-pago` expone solo los canales habilitados y la llave Bre-B aprobada por el consejo.
- **MFA:** la aprobación de certificados exige rol ADMIN, y todo ADMIN entra con MFA obligatorio (Fase 1).
- **Conciliación de parqueadero (Fase 10):** los pagos de parqueadero por llave Bre-B que la Fase 4 deja `POR_CONCILIAR` se cruzan con el extracto en la pestaña *Llave Bre-B parqueadero* de la cartera (ver Fase 10).
- **Pendiente:** los formatos de extracto de Bancolombia y Davivienda se detectan por los encabezados habituales y **deben validarse con archivos reales** de cada banco antes de producción.
- [x] KPIs del admin: % de recaudo, listado de morosos y cartera por edad (`GET /cartera/indicadores`, pestaña *Indicadores*).
- [x] Pruebas unitarias: la suma exacta del presupuesto, la imputación y las transiciones de estado (`backend/tests/unit/test_cartera.py`).

#### Revisión del módulo de documentos y notificaciones (migración 0030)

Migración `0030_revision_documentos.sql`. Corrige la generación de PDF, el almacenamiento de archivos y las bandejas de salida de correos y avisos push.

- **Cuenta de cobro y recibo:** si la unidad tiene un arriendo vigente, el PDF solo lista las deudas desde el primer periodo de ese arriendo (el mismo corte que la app aplica al arrendatario y a su hogar). El documento es uno solo y le llega a todos, así que **el propietario tampoco ve en el PDF las deudas anteriores al arriendo**; las sigue viendo completas en la app y la administración, en la cartera. Los destinatarios son solo las membresías vigentes hoy (ya empezaron y no han terminado) de cuentas habilitadas. Lo mismo aplica al saldo pendiente del recibo y a los destinatarios del informe de recaudo.
- **Generación idempotente:** `trabajos_documento` tiene `estado` (`PENDIENTE`, `PROCESADO`, `FALLIDO`), `procesado_en`, `intentos`, `siguiente_intento_en` y `ultimo_error`. El documento y la marca de procesado se guardan en la misma transacción. El worker bloquea el trabajo del mensaje (`FOR UPDATE`) y no hace nada si ya no está pendiente, así que un mensaje repetido de SQS no genera otra versión ni otro correo. El relevo toma los trabajos con `FOR UPDATE SKIP LOCKED` y marca cada uno como publicado en su propio punto de guardado. Si falla la generación, se deshace solo lo de ese trabajo (el PDF que alcanzó a subir se borra) y se suma un intento: el trabajo queda sin publicar hasta el siguiente intento, con espera exponencial (`DOCUMENTOS_MAX_INTENTOS`, `DOCUMENTOS_SEGUNDOS_REINTENTO` y `DOCUMENTOS_MAX_SEGUNDOS_REINTENTO`, por defecto 5 intentos entre 1 minuto y 1 hora). Al agotar los intentos queda `FALLIDO` y los demás trabajos siguen. La migración da por procesados los trabajos ya publicados que tienen documento o que se publicaron hace más de 14 días, la retención máxima de SQS.
- **Bucket de archivos:** `infra/data.yaml` borra las versiones no actuales a los 30 días (parámetro `DiasVersionesAnteriores`), limpia los marcadores de borrado vencidos y aborta las cargas incompletas a los 7 días.
- **Archivos huérfanos:** `guardar_archivo` registra en la unidad de trabajo la compensación de cada objeto que sube. Si la transacción o el punto de guardado en curso se revierte, el objeto se borra de S3. **No se implementó una tarea que busque huérfanos**, porque exigiría listar todo el bucket y cruzarlo con `archivos`. El riesgo que queda es una caída del proceso entre la subida y la confirmación: el objeto queda sin fila y nadie puede descargarlo.
- **Fotos sin metadatos:** por defecto, `guardar_archivo` re-codifica las fotos JPG y PNG sin EXIF (ubicación GPS, modelo del teléfono, textos). Si una ruta admite imágenes y no pasa el limpiador, falla. Solo conservan el original los soportes contables y los documentos de terceros, cuyo contenido y hash deben ser los recibidos: comprobantes de pago de cuotas, soportes de egresos y del fondo de imprevistos, y documentos radicados por proveedores.
- **Informe de recaudo:** la tarea es diaria y genera el informe del mes anterior cualquier día, no solo el primero del mes, así que un día perdido se recupera en la siguiente ejecución. Cada conjunto va en su propio punto de guardado, con un candado transaccional por informe, y se genera una sola vez por periodo.
- **Despacho de correos:** el despachador toma un lote en una transacción corta (quedan `ENVIANDO` con `tomado_en`) y la confirma. Luego envía sin transacción abierta y cierra cada correo en su propia transacción. Un fallo programa el siguiente intento con espera exponencial (`CORREO_SEGUNDOS_REINTENTO` y `CORREO_MAX_SEGUNDOS_REINTENTO`); al agotar `CORREO_MAX_INTENTOS` el correo queda `FALLIDO`. Los `ENVIANDO` con más de `CORREO_MINUTOS_ABANDONO` minutos se retoman.
- **Lista de supresión:** un rebote permanente (`Permanent`) o una queja de SES agregan la dirección a `correos_suprimidos`; los rebotes transitorios no. A una dirección suprimida no se le envía nada: su correo queda `SUPRIMIDO`. La lista de usuarios del ADMIN y los órganos del conjunto en la plataforma muestran «Correo suprimido». El ADMIN lo quita con `POST /usuarios/{membresiaId}/quitar-supresion-correo` y el SUPER_ADMIN con `POST /plataforma/correos-suprimidos/quitar`; los dos quedan en la auditoría (`QUITAR_SUPRESION_CORREO`). La migración llena la lista con las quejas y los rebotes permanentes ya registrados.
- **Avisos push por bandeja de salida (`avisos_push`):** la petición solo encola el aviso en su transacción; si se revierte, no sale nada, y `AvisosDiferidos` sigue funcionando igual. Al confirmar, el API despierta a su despachador para que el aviso salga de inmediato; el worker y la tarea periódica también despachan. El envío va sin transacción abierta, con concurrencia acotada (`PUSH_CONCURRENCIA`), `SKIP LOCKED` y reintentos con espera exponencial (`PUSH_MAX_INTENTOS`, `PUSH_SEGUNDOS_REINTENTO`, `PUSH_MAX_SEGUNDOS_REINTENTO`). Los avisos tomados con más de `PUSH_MINUTOS_ABANDONO` minutos se retoman. Las suscripciones que responden 404/410 se borran. Si el aviso no llega por push, sale por correo cuando lo admite (`RESPALDO`); quien no tiene ningún dispositivo suscrito recibe el correo de una vez.
- **SSRF en push:** solo se aceptan suscripciones HTTPS, sin usuario, por el puerto 443, a un host (no una IP literal) de `PUSH_HOSTS_PERMITIDOS`. La lista va separada por comas y un nombre con punto inicial admite subdominios; por defecto, FCM, Apple, Mozilla y WNS. Cualquier otro host responde `422 SERVICIO_PUSH_NO_PERMITIDO`. El envío no sigue redirecciones y, si el host ya no está en la lista, la suscripción se trata como caducada.
- **Retención:** pasados los días que fija la plataforma (`retencion_plataforma.dias_cuerpo_correos`, 90 por defecto) se vacían el asunto y el cuerpo de los correos ya despachados (`depurado_en`); se conservan el estado, el destinatario, el tipo y las fechas como evidencia. Los avisos push cerrados se borran a los `retencion_plataforma.dias_avisos_push` días (30 por defecto). Los dos plazos los edita el SUPER_ADMIN en `/plataforma/retencion` (migración 0036). Lo que sigue en cola de un conjunto inactivo queda `DESCARTADO`, salvo sus facturas de suscripción. Al deshabilitar una cuenta se borran sus suscripciones push, y una tarea periódica borra las de las cuentas inactivas; si la cuenta se habilita de nuevo, la app vuelve a registrar la suscripción del dispositivo al entrar.
- **Listado de documentos:** el AUDITOR y el REVISOR_FISCAL ya no ven en `GET /cartera/documentos` las citaciones ni las decisiones de convivencia, igual que en su descarga.
- **Menores:** la hora «Generado el» de los PDF se muestra en la zona horaria de operación. Las descargas abren la pestaña en el mismo clic, antes de pedir la URL firmada, porque Safari en iOS bloquea `window.open` fuera del gesto del usuario. En *Documentos*, «Retirar» pide confirmación y el campo de archivo se limpia después de publicar.
- **Despliegue:** la migración agrega restricciones (`CHECK`) a `envios_correo` y `trabajos_documento` y llena los datos nuevos en la misma transacción. Conviene aplicarla con el worker detenido o drenado, para que no queden correos `EN_COLA` a medio enviar ni trabajos en vuelo sin marcar. Los nuevos parámetros (`PUSH_*`, `CORREO_*` y `DOCUMENTOS_*`) tienen valores por defecto.
- **Pruebas:** en `backend/tests/api/test_revision_documentos.py`:
  - PDF sin deudas anteriores al arriendo y destinatarios vigentes.
  - Reintento con espera y `FALLIDO` sin bloquear a los demás; mensaje repetido del worker.
  - Compensación del archivo al revertir.
  - Fotos sin EXIF y comprobante intacto.
  - Informe de recaudo cualquier día y una sola vez.
  - Reintentos y abandono de correos.
  - Supresión por rebote y queja, y su retiro por el ADMIN y el SUPER_ADMIN.
  - Bandeja de avisos push: reversión, caducadas, reintentos, respaldo y abandono.
  - Suscripciones push a hosts no admitidos.
  - Retención.
  - Listado del AUDITOR.

  En `backend/tests/unit/test_mensajeria.py`: hosts de push, espera exponencial, eventos de SES y hora local del PDF. En el frontend, `shared/descargas.spec.ts`.

#### Retenciones configurables (migración 0036)

Migración `0036_retenciones_configurables.sql`. Los plazos de retención que eran constantes del código pasan a la base, con los mismos valores por defecto. Las tareas periódicas leen el valor vigente en cada corrida: acortar un plazo aplica también a lo que ya existe en la siguiente ronda. Todos admiten de 1 a 3650 días (`CHECK` en la base y validación en el esquema de entrada y en la sección).

| Plazo | Quién lo fija | Dónde | Por defecto | Qué se borra | Tarea |
|---|---|---|---|---|---|
| `dias_emprendimientos_cerrados` | Cada conjunto (ADMIN propone, el consejo aprueba) | Configuración del conjunto, pestaña **Retención de datos** (sección `RETENCION`, parámetro `retencion.dias_emprendimientos_cerrados`, tabla `configuracion_retencion`) | 90 | WhatsApp, teléfono, sitio web y fotos de los emprendimientos rechazados o retirados, contados desde su último cambio. Quedan nombre, categoría, estado y motivo | `emprendimientosAnonimizados` |
| `dias_eventos_domicilios` | tuCasa (SUPER_ADMIN) | `GET`/`PUT /plataforma/retencion`, pantalla **Retención de datos** de la plataforma (tabla `retencion_plataforma`, una fila) | 90 | Eventos cerrados con las apps de domicilios y marcas de pedidos cancelados | `eventosDomiciliosPurgados` |
| `dias_cuerpo_correos` | tuCasa (SUPER_ADMIN) | Igual | 90 | Asunto y cuerpo de los correos ya despachados (quedan estado, destinatario, tipo y fechas) | `correosDepurados` |
| `dias_avisos_push` | tuCasa (SUPER_ADMIN) | Igual | 30 | Avisos push cerrados | `avisosPushPurgados` |

- **Por conjunto:** la fila de `configuracion_retencion` se crea con un disparador al crear el conjunto (los existentes la reciben en la migración). La tarea calcula en SQL el corte de cada conjunto y lo procesa en su propio punto de guardado.
- **Plataforma:** solo el SUPER_ADMIN lee y cambia los plazos (los demás reciben `403`). Cada cambio queda en `audit_log` (`RETENCION_PLATAFORMA_ACTUALIZADA`) con `antes`, `despues` y la lista de `cambios`; guardar los mismos valores no escribe nada. Si la fila no existe, se crea con los valores por defecto de las columnas: nunca se toman del código.
- **Pruebas:** `backend/tests/api/test_retenciones.py` (el cambio del plazo cambia lo que borra cada tarea, rangos en el API y en la base, `403` para quien no es ADMIN o SUPER_ADMIN y auditoría del antes y el después); `test_sin_datos_quemados.py` vigila que los plazos no vuelvan a ser constantes; en el frontend, `e2e/retencion.spec.ts` y el caso de alineación de las dos pantallas a 1280 y 375 px.

### Fase 6 — Zonas comunes, comunicados y PQRS

- [x] Configuración de zonas comunes y calendario de reservas.
- [x] Validación en servidor de horario, cruces y bloqueo por mora. Aprobación o rechazo por el admin.
- [x] Muro de comunicados con anuncios fijados y adjuntos.
- [x] PQRS con radicado consecutivo, evidencia, hilo de mensajes, respuesta oficial y flujo de estados.
- [x] Convivencia: conductas tipificadas, proceso con citación, descargos, decisión, recurso y firmeza; documentos PDF; paso de la multa en firme a la cuenta de cobro.
- [x] Mantenimientos, proveedores, contratos y pólizas con alertas de vencimiento.
- [x] KPIs restantes del dashboard (PQRS abiertas, accesos del día).
- [x] Pruebas E2E (Playwright) de los criterios de aceptación.

**Notas de implementación de la Fase 6:**

- **Módulos:** `application/reservas.py`, `comunicados.py`, `pqrs.py`, `convivencia.py`, `mantenimientos.py` (proveedores, contratos, pólizas, activos y planes) y `tablero.py`; routers `api/v1/comunidad.py` y `api/v1/gestion.py`. Las zonas comunes y las conductas sancionables se configuran en dos pestañas nuevas de la ventana de configuración (`ZONAS_COMUNES` y `CONVIVENCIA`), sujetas a aprobación del consejo como las demás.
- **Reservas:** el servidor bloquea la zona (`FOR UPDATE`) y valida que la franja esté en el horario, no supere el máximo de horas ni la anticipación, no esté en el pasado ni exceda la capacidad y no se cruce con otra reserva; la restricción `EXCLUDE` de la base de datos es el respaldo ante carreras (`409 FRANJA_OCUPADA`). El bloqueo por mora es opcional por zona (las zonas de recreo no son servicios esenciales, Ley 675 art. 30) y mira las cuentas de cobro con saldo y fecha de vencimiento pasada. Una zona con alquiler o que exige aprobación deja la reserva pendiente hasta que la administración la confirma. El propietario que no reside en la unidad no reserva.
- **Comunicados:** el contenido es texto plano; la app respeta los saltos de línea y nunca interpreta HTML. Retirar un comunicado lo oculta (borrado lógico).
- **PQRS:** radicado `PQRS-AAAA-NNNN` por conjunto y año. Estados: la respuesta oficial de la administración la deja *Resuelta*; una respuesta de la administración sobre una abierta, o del residente sobre una resuelta, la deja *En proceso*; solo se cierra desde *Resuelta*. El consejo la consulta sin responder; auditoría y revisoría ven solo el resumen.
- **Convivencia:** los plazos de descargos y recurso cuentan días hábiles de lunes a viernes; **los festivos no se descuentan** (no hay calendario oficial de festivos cargado). Cuando decide el consejo, votan los consejeros convocados al abrir la ronda y decide la mayoría absoluta de los habilitados: los que ya votaron más los convocados que siguen en el consejo. Si un convocado sale del consejo sin votar, la tarea periódica `rondasConsejo` decide la ronda cuando el resultado ya no puede cambiar. Cuando decide la asamblea, la administración registra la decisión con el acta publicada en Documentos. La multa se ajusta al tope del art. 59 de la Ley 675 (dos cuotas ordinarias mensuales de la unidad) y la decisión lo dice; si la unidad no tiene cuota ordinaria vigente, el tope es cero y no se impone multa. La firmeza la aplica la tarea periódica `sancionesEnFirme` al vencer el plazo del recurso, y la multa en firme entra en la siguiente cuenta de cobro como un ítem más (`esMulta`).
- **Alertas de vencimiento:** la tarea periódica `alertasVencimientos` avisa de pólizas a la administración y al consejo a los 60, 30 y 7 días y el día del vencimiento; de contratos a la administración cuando entran en su ventana de alerta; y de mantenimientos a la administración al entrar en la ventana y también al consejo cuando ya están vencidos. Cada alerta se envía una sola vez por umbral o fecha. Una ejecución de mantenimiento de un activo que exige certificación no se registra sin el certificado y su vencimiento; la próxima fecha es la menor entre la frecuencia del plan y el vencimiento del certificado. Una ejecución con fecha anterior a otra ya registrada queda en el historial, pero no reprograma el plan. En el tablero, un contrato cuenta como "por vencer" solo entre su ventana de alerta y su fecha de fin, y una póliza deja de contar (y de alertar) cuando otra la renueva de forma explícita (ver «Revisión del módulo» abajo; un conjunto puede tener varias pólizas del mismo tipo).
- **Rutas del frontend:** `/zonas-comunes`, `/comunicados`, `/pqrs`, `/pqrs/:id`, `/convivencia`, `/convivencia/:id` y `/mantenimientos`; cada pantalla adapta sus acciones al rol del conjunto activo (en lugar de repartirlas en `/admin/**` y `/residente/**` como sugiere la sección 7.3).
- **E2E:** `npm run e2e` levanta `ng serve` y ejecuta Playwright (`frontend/e2e`). La sesión de Cognito y las respuestas del API se reemplazan dentro de cada prueba con dobles tipados con el contrato generado del OpenAPI; esos datos viven solo en `e2e/`. Las reglas de negocio (horarios, cruces, mora, tope de la multa, mayorías, firmeza) se prueban contra PostgreSQL en `backend/tests/api/test_comunidad.py` y `test_gestion.py`.
- **Revisión del módulo (migración `0026_revision_comunidad.sql`):**
  - *Recaudo y devolución de reservas:* al confirmar una reserva con alquiler se fija `pagada_en` (la fecha del recaudo), que ya no cambia. Cancelar una reserva pagada registraba la devolución completa en la reserva (`reembolsada_en`, `reembolso_valor` y `reembolsada_por_id`); **la migración `0034` reemplaza ese registro por la política de devolución por tramos** (ver «Devoluciones y descargos» abajo). La exportación contable registra el alquiler en el mes del recaudo (aunque la reserva se cancele después) y la devolución como un comprobante de egreso (desde la `0034`, en el mes en que la administración la marca pagada), que debita el ingreso de zonas comunes (y el IVA si la factura electrónica lo separó) y acredita caja o bancos. Las reservas pagadas antes de la migración toman `pagada_en` de la auditoría `RESERVA_CONFIRMADA` y, si ya estaban canceladas, se consideran devueltas en la fecha de su cancelación.
  - *Vencimiento y tope:* la tarea periódica `reservasVencidas` cancela, con motivo, aviso y auditoría, las reservas pendientes que superan `zonas.horas_vencimiento_pendiente` (48 h por defecto) o cuya franja ya empezó; cada reserva va en su propio punto de guardado. `zonas.max_reservas_activas` (2 por defecto) limita las reservas pendientes o confirmadas aún por usar de una unidad en una misma zona (`409 TOPE_RESERVAS`). Ambas reglas se configuran en la sección de zonas comunes. Al confirmar, la administración no puede aprobar una franja que ya empezó (`409 FRANJA_PASADA`) y se vuelven a validar la mora y la restricción por sanción.
  - *Historial por ocupante:* el propietario ve todo el historial de su unidad (PQRS, reservas y procesos de convivencia); el arrendatario y el familiar ven lo creado desde la fecha de inicio de su membresía, no lo del ocupante anterior. En una PQRS responden y cierran la administración, quien la radicó y su hogar vigente en la unidad (el titular y sus familiares); otro residente de la unidad la lee, pero no responde (`puedoResponder` en el detalle).
  - *Convivencia:* el proceso copia la multa y los días de restricción de la conducta al abrirse, y decide con esa copia (editar la conducta no cambia los procesos abiertos). Los consejeros que residen en la unidad del proceso quedan impedidos: no se convocan a la ronda y el expediente lo registra (actuación `IMPEDIMENTO`). Si no queda ninguno, desde la `0034` el proceso pasa a *Pendiente de instancia* (ver abajo).
  - *Pólizas:* la renovación es explícita (`reemplazaAId`): la nueva debe ser del mismo tipo, vencer después y cada póliza se renueva una sola vez (`409 POLIZA_YA_RENOVADA`). El número puede repetirse con otra vigencia (llave única por aseguradora, número e inicio). El tablero y las alertas ignoran las pólizas renovadas.
  - *Activos y planes:* los cambios quedan auditados con el valor anterior y el nuevo. Aplazar la próxima fecha, desactivar un plan o quitar la exigencia de certificación de un activo exige motivo (`422 MOTIVO_REQUERIDO`); si el plan ya estaba vencido o en su ventana de aviso, se avisa al consejo.
  - *Tareas periódicas:* `reservasVencidas`, `sancionesEnFirme` y `alertasVencimientos` procesan cada ítem en su punto de guardado (un ítem que falla queda en la bitácora y se reintenta en la siguiente corrida) y envían sus avisos push después de confirmar la transacción. La firmeza toma los procesos con `FOR UPDATE SKIP LOCKED` y vuelve a revisar el estado tras bloquearlos.
  - *Portería y radicados:* `GET /porteria/reservas` devuelve solo zona, unidad, franja, asistentes y estado (sin valor, observaciones ni nombre de quien reservó). Los radicados de PQRS y convivencia usan el año local del conjunto. En el frontend, reservar y autorizar visitas solo ofrece las unidades donde la persona vive (el propietario no residente consulta, pero no reserva).
  - *Aislamiento:* los mensajes de PQRS y las actuaciones de convivencia llevan `conjunto_id` con llaves compuestas hacia su PQRS o proceso y hacia el archivo adjunto; las consultas de votos, actuaciones, mensajes, multas y marcas de alerta filtran por conjunto.
  - Pruebas: `backend/tests/api/test_revision_comunidad.py` y `backend/tests/unit/test_contabilidad.py` (devolución de reserva).
- **Devoluciones y descargos (migración `0034_devoluciones_descargos.sql`):**
  - *Política de devolución:* la sección de zonas comunes tiene el parámetro `zonas.tramos_devolucion`, una lista de tramos `{horasMinimas, porcentaje}` (tabla `tramos_devolucion_reserva`). La migración deja un único tramo de 0 h al 100 % (todo se devuelve, como antes). Los tramos no repiten horas, el porcentaje va de 0 a 100, las horas de 0 a 8.760 y debe haber un tramo desde 0 h (`422`). Los cambia la administración con el motor de configuración (en operación, con aprobación del consejo) y la auditoría guarda el antes y el después. Cualquier miembro consulta la política vigente en `GET /zonas-comunes/politica-devolucion`, y la app la muestra al cancelar con la estimación de lo que se devolvería.
  - *Cálculo:* al cancelar una reserva pagada, el servidor mide las horas entre la cancelación y el inicio de la reserva en la hora local del conjunto (se truncan a centésimas), aplica el tramo de más horas mínimas que alcanza esa anticipación y redondea a pesos con `HALF_UP` (`Decimal`). Si cancela la administración, se devuelve el 100 %. Queda una fila en `devoluciones_reserva` con el valor pagado, el porcentaje, el valor, el motivo y el detalle del cálculo (`calculo`, JSON). Con valor 0 queda *Sin devolución*, como constancia. Con valor mayor que 0 queda *Pendiente*, y la administración recibe un aviso. El residente recibe el aviso de la cancelación con el valor que se le devolverá (o con la constancia de que no hay devolución). La factura electrónica solo se anula si la reserva no estaba pagada o si la devolución es completa.
  - *Pago:* la administración ve las devoluciones pendientes en *Zonas comunes* (`GET /reservas/devoluciones?estado=PENDIENTE`) y las marca pagadas (`POST /reservas/{id}/devolucion/pago`, multipart) con medio, fecha (no futura ni anterior a la cancelación), referencia y soporte opcional. El soporte se guarda con el original conservado y se descarga en `GET /reservas/{id}/devolucion/soporte`. Marcarla pagada queda en la auditoría (`RESERVA_DEVOLUCION_PAGADA`, con antes y después) y avisa al residente. `409 DEVOLUCION_NO_PENDIENTE` si no estaba pendiente.
  - *Contabilidad:* el alquiler sigue como ingreso en el mes del recaudo. La parte retenida no se mueve. El comprobante `REEMBOLSO_RESERVA` sale solo de las devoluciones *Pagadas*, en la fecha local en que la administración las marcó (`pagada_en`; la fecha de pago que digita es informativa), y por el valor devuelto. Si la factura separó IVA, se devuelve la parte proporcional (`iva × devuelto / recaudado`, `HALF_UP`; con devolución completa, todo el IVA).
  - *Descargos sin consejo:* los descargos siempre se aceptan y quedan en el expediente. Si al abrir una votación (decisión o recurso) no hay consejeros habilitados (todos impedidos o el consejo vacío), el proceso pasa a *Pendiente de instancia* (`PENDIENTE_INSTANCIA`, conservando la ronda): el expediente registra la actuación `SIN_INSTANCIA`, la administración recibe un aviso y **no corre ningún plazo contra la unidad**. Desde ahí la administración, con motivo, puede: (a) reabrir la votación (`POST /convivencia/procesos/{id}/reapertura`, actuación `REAPERTURA`; `409 SIN_CONSEJO` si sigue sin consejeros); (b) remitir el proceso a la asamblea (`POST /convivencia/procesos/{id}/remision-asamblea`, multipart), que registra la decisión (sancionar o archivar) con la fecha de la asamblea y el acta como archivo (actuación `REMISION_ASAMBLEA`); en la ronda de decisión, al sancionar, fija multa o días de restricción dentro de los topes copiados de la conducta (`422 MULTA_EXCEDE_CONDUCTA`, `DIAS_EXCEDEN_CONDUCTA`, `SIN_MULTA_NI_DIAS`); en la del recurso confirma o revoca. Después sigue el flujo normal (plazo de recurso y firmeza); (c) archivar con motivo.
  - *Riesgos de la migración:* las reservas que la `0026` dio por devueltas (`reembolsada_en` no nula) pasan a `devoluciones_reserva` como *Pagadas* (`migrada = true`), con `pagada_en = reembolsada_en`, valor y porcentaje tomados de `reembolso_valor`, sin medio, fecha de pago ni referencia (no existían), y un `calculo` que indica el origen `MIGRACION_0026`. Así, la exportación contable de meses ya exportados no cambia. Después se eliminan las columnas `reembolsada_en`, `reembolso_valor` y `reembolsada_por_id` de `reservas_zona`, y sus restricciones e índice: quien lea esas columnas fuera de la aplicación debe pasar a `devoluciones_reserva`. Los CHECK de estado de proceso y de tipo de actuación se reemplazan para admitir los valores nuevos.
  - *Decisiones abiertas:* (1) la cancelación por la administración devuelve siempre el 100 %, sin importar la anticipación; (2) una devolución parcial no anula la factura electrónica ni genera nota crédito parcial (queda pendiente para cuando se conecte el proveedor); (3) la fecha contable de la devolución es la del registro del pago, no la que se digita; (4) se permiten tramos no monótonos (más anticipación con menor porcentaje), pues la validación solo exige horas únicas y un tramo desde 0 h.
  - Pruebas: `backend/tests/api/test_devoluciones_descargos.py`, `backend/tests/unit/test_devoluciones.py`, `backend/tests/unit/test_contabilidad.py` (IVA proporcional) y los e2e `reservas.spec.ts`, `restriccion-zonas.spec.ts` (tramos), `convivencia.spec.ts` (pendiente de instancia) y `alineacion.spec.ts`.

### Fase 7 — Transparencia, auditoría e informes

- [x] Categorías y presupuesto de egresos, registro de egresos con soporte obligatorio, anulación con motivo y vínculo con el extracto bancario.
- [x] Aprobación de egresos por el consejo: mayoría hasta el umbral y unanimidad por encima, suma por proveedor en 30 días, recordatorios, egresos urgentes con ratificación y alerta por débitos sin egreso aprobado.
- [x] Lista de disponibilidad de auditores, sorteo mensual con rotación sin repetición y semilla verificable, aceptación o reemplazo, membresía temporal y cierre del turno con informe.
- [x] Módulo del auditor: consultas financieras en lectura, registro de accesos a datos sensibles, hallazgos con evidencias, respuestas y publicación.
- [x] Alertas automáticas para auditores y consejo (pagos sin respaldo bancario, egresos sin soporte o duplicados, exoneraciones altas, diferencias de caja, cambios de configuración).
- [x] Exportación contable con mapeo PUC (Siigo, World Office, Helisa, CSV genérico).
- [x] Facturación electrónica de ingresos gravados por API con el proveedor elegido, activable por conjunto solo con el concepto tributario adjunto. Se conectó en la Fase 11 (Factus); cubre el parqueadero de visitantes, el alquiler de zonas comunes y, desde la Fase 24, las reservas de externos.
- [x] `informes.py`: informe mensual y anual con cifras agregadas, PDF con hash, publicación en "Transparencia" y envío por correo a propietarios.
- [x] Pruebas que garanticen que ningún informe a la comunidad contiene datos personales ni unidades identificables, y que ni arrendatarios ni familiares pueden consultarlos por la app ni por el API.

**Notas de implementación de la Fase 7:**

- **Módulos:** `application/egresos.py`, `auditores.py`, `hallazgos.py`, `alertas.py`, `accesos_sensibles.py`, `contabilidad.py` e `informes.py`; routers `api/v1/transparencia.py`, `contabilidad.py` e `informes.py`; escritores contables en `infrastructure/contabilidad/` (uno por formato, detrás del puerto `EscritorContable`). Tres pestañas nuevas en la ventana de configuración (`EGRESOS`, `AUDITORIA` y `CONTABILIDAD`); todo cambio en ellas pasa por el consejo, porque estas reglas vigilan a la propia administración.
- **Valores iniciales** (los define la migración `0007` y cada conjunto los ajusta en su configuración): umbral de unanimidad y tope de pago urgente de $5.000.000, recordatorio de votación cada 3 días, pagos urgentes permitidos; 1 auditor por mes, 2 días para aceptar el turno, 15 para el informe de cierre y 15 para responder un hallazgo; alerta de pago sin respaldo bancario a los 30 días y de débito sin egreso a los 5 días; exportación en CSV genérico y facturación electrónica desactivada.
- **Egresos:** el consecutivo es por conjunto y año. Al enviar, la regla (mayoría o unanimidad) se fija con el egreso más los del mismo proveedor que siguen vigentes y cuya fecha está a 30 días o menos de la suya, o que se enviaron en los últimos 30 días (así una fecha antigua no lo saca del acumulado), y no cambia después. El envío bloquea al proveedor para que dos envíos simultáneos se cuenten entre sí. El umbral y el tope urgente valen como mínimo $1. Votan los consejeros activos al enviar, salvo quien registró o pagó el egreso (aunque también sea consejero); si todo el consejo cambia antes de votar, la votación pasa al consejo vigente. La tarea `votacionesEgresos` recuerda a quien no ha votado y decide cuando el resultado ya no puede cambiar; cada egreso se revisa en su propio punto de guardado, así un error en uno no deshace los demás. Un pago urgente se registra desde el borrador con su motivo y queda pendiente de ratificación; el tope cubre la suma de los urgentes al mismo proveedor en 30 días, y si el consejo no lo ratifica se genera la alerta `EGRESO_NO_RATIFICADO`. Un pago ordinario no puede tener fecha anterior al día en que el consejo lo aprobó. Un egreso rechazado devuelve su documento radicado a la bandeja. Un soporte con el mismo hash que otro egreso genera `SOPORTE_DUPLICADO`. Al pagar se registran las retenciones que el conjunto descuenta, y solo se liga al egreso un débito del extracto por el neto (valor menos retenciones); los débitos sin egreso pasado el plazo generan `DEBITO_SIN_EGRESO`. Un proveedor es único por su NIT sin dígito de verificación ni ceros a la izquierda (migración `0020`).
- **Propietarios auditores:** el sorteo (tarea `turnosAuditoria`) excluye a quien tiene rol de administración, consejo o revisoría, a quien ya no es propietario de la unidad inscrita, a quien es proveedor del conjunto y, si se configura, a quien está en mora. Ordena por menos turnos cumplidos y más tiempo sin auditar; los empates los decide el SHA-256 de `semilla:usuario`, y la semilla y la lista ordenada quedan publicadas para que cualquiera reproduzca el sorteo. Al aceptar (con el compromiso de confidencialidad) el propietario recibe una membresía AUDITOR de solo lectura que termina al vencer el plazo de cierre; si declina o no responde se sortea un reemplazo. La tarea solo declina un turno que sigue ASIGNADO y solo marca sin cierre uno que sigue ACEPTADO, así no pisa una aceptación o un cierre que llegó mientras corría.
- **Accesos a datos sensibles:** cada consulta del consejo, la auditoría o la revisoría a datos personales (estados de cuenta, cuentas de cobro y pagos de cada unidad) queda registrada con persona, rol, recurso y fecha, y se consulta en *Control y auditoría → Accesos a datos personales*.
- **Contabilidad:** se exporta un mes ya cerrado. Las fechas de los hechos se toman en la zona horaria del conjunto y el mes se exporta solo cuando los intereses de mora ya se liquidaron hasta después de su último día (`409 INTERESES_SIN_LIQUIDAR` si no); así entran también los intereses de cuentas que se saldaron a mitad de mes. Cada concepto de cobro, categoría de egreso y cuenta base necesita su cuenta del PUC (`422 MAPEOS_CONTABLES_FALTANTES` dice cuáles faltan); los canales de recaudo sin cuenta propia usan la de bancos. Siigo, World Office y Helisa exigen los códigos de comprobante (World Office también el código de la empresa). Siigo sale en `.xlsx` de hasta 500 filas por archivo (varios archivos van en un `.zip`); World Office y Helisa en Excel 97 (`.xls`); el genérico en CSV con `;` y BOM UTF-8. Cada exportación guarda el archivo con su SHA-256 y queda en la auditoría. Un pago aprobado o conciliado con fecha de un mes anterior (o la anulación de un pago) corrige la mora de la cuenta desde esa fecha, pero no reescribe el interés contable de los meses cerrados: la diferencia de cada mes queda en `ajustes_interes_mora` (cuenta, mes de origen, valor positivo o negativo) y se contabiliza como interés del mes de la aprobación; el libro de un mes ya exportado se reconstruye idéntico. **Los formatos de Siigo, World Office y Helisa deben validarse importando un archivo real en el software de un contador antes de producción.**
- **Informes de transparencia:** la tarea `informesTransparencia` publica el informe del mes anterior el día 1 de cada mes; la administración publica el anual para la asamblea cuando el año ya cerró (`409 INFORME_YA_PUBLICADO` si se repite). Solo contienen cifras agregadas y los títulos de los hallazgos que el auditor publicó; nada identifica a una persona, un proveedor ni una unidad. Los ven los propietarios y los órganos de control; arrendatarios y familiares reciben `403` (lo prueba `backend/tests/api/test_informes.py`).
- **Rutas del frontend:** `/egresos`, `/egresos/:id`, `/control` (hallazgos, alertas, propietarios auditores y accesos; `?pestana=alertas|auditores|accesos` abre esa pestaña, y así enlazan los avisos push y los correos), `/control/hallazgos/:id`, `/contabilidad` y `/transparencia`. Las entradas *Control y auditoría* e *Informes de transparencia* del menú se muestran a los propietarios, no a arrendatarios ni familiares.
- **E2E:** `frontend/e2e/transparencia.spec.ts` cubre la votación de un egreso, el pago con comprobante, la inscripción y aceptación del turno de auditoría, el aviso de cuentas faltantes en la exportación y la consulta del informe mensual.

### Fase 8 — Plataforma SaaS y suscripciones

- [x] Pantallas de SUPER_ADMIN: conjuntos, administradores, tarifa base general (tramos, mínimo, descuento anual, prueba y gracia) con versiones, condiciones negociadas por conjunto y suscripciones.
- [x] `suscripcion_service.py`: conteo de viviendas, cálculo con tarifa base y condiciones negociadas, periodicidad mensual o anual con descuento, generación de facturas (cron) con detalle del cálculo, PDF y envío por correo.
- [x] Registro manual de pagos de suscripción y transición automática de estados (EN_MORA, SUSPENDIDA con solo lectura para la administración).
- [x] Métricas globales: conjuntos activos, viviendas totales, ingresos recurrentes y suscripciones en mora.

**Notas de implementación de la Fase 8:**

- **Módulos:** dominio puro en `domain/suscripciones.py` (validación de tramos y condiciones, liquidación, periodos y estados), puerto `RepositorioSuscripciones` en `domain/puertos_suscripciones.py` con su adaptador SQL en `infrastructure/repositories/suscripciones.py`, casos de uso en `application/suscripciones.py` (equivale al `suscripcion_service.py` del plan) y router `api/v1/suscripciones.py`. Migración `0008_suscripciones.sql`.
- **Sin valores quemados:** la tarifa (tramos, mínimo, descuento anual, días de prueba, de gracia y de pago) y los datos de tuCasa que salen en la factura (razón social, NIT, dirección, correo e instrucciones de pago) los registra el SUPER_ADMIN en *Tarifa y facturación*. Mientras no existan no se puede crear una suscripción (`409 SIN_TARIFA_BASE`, `409 SIN_DATOS_FACTURACION`).
- **Versiones de la tarifa:** cada versión es inmutable (lo impide un trigger) y tiene fecha de vigencia futura o de hoy (`422 VIGENCIA_PASADA`); a un periodo le aplica la versión vigente en su primer día. Los tramos empiezan en 1, son contiguos y el último queda abierto (`422 TRAMOS_INVALIDOS`). El cobro es escalonado: cada vivienda paga el valor del tramo en el que cae al llenarlos en orden (`repartir_en_tramos`), y la factura trae un renglón por tramo.
- **Periodos y facturación:** los periodos se anclan al primer día de cobro (el día siguiente al fin de la prueba), sin prorrateo; un periodo que empieza el 31 termina el día anterior al mismo día del mes siguiente, ajustado al último día del mes. La tarea diaria `suscripciones` termina las pruebas, emite las facturas de los periodos que ya empezaron (hasta 24 atrasados por corrida), marca vencidas las que pasaron su fecha y recalcula el estado. La factura vence `dias_pago` días después de emitida, usa un consecutivo global y encola su PDF, que se envía al correo de la administración del conjunto (o a sus ADMIN si no tiene). En una anual, las viviendas que se agregan durante el año se cobran en la renovación, que usa el conteo de ese momento. Una factura en $0 nace pagada.
- **Corrección de errores:** una factura sin pagos se anula con motivo (`409 FACTURA_NO_ANULABLE` si tiene pagos) y el periodo se vuelve a emitir con las condiciones vigentes. Las condiciones negociadas empiezan hoy o después; para cambiar una se termina (fecha de fin) y se registra otra. `DIAS_PRUEBA` solo se negocia durante la prueba y recalcula su fin (`409 PRUEBA_TERMINADA`).
- **Pagos y estados:** el SUPER_ADMIN registra pagos manuales parciales o totales (`422 PAGO_EXCEDE_SALDO`, `422 FECHA_FUTURA`); son inmutables. Con alguna factura vencida con saldo la suscripción pasa a `EN_MORA`; cuando la más antigua supera los días de gracia (los de la tarifa o los negociados), a `SUSPENDIDA`; al pagarse vuelve a `ACTIVA`. Cada cambio queda en la auditoría y se avisa a los ADMIN del conjunto por push (o por correo si no lo tienen activo).
- **Acceso:** con la suscripción `SUSPENDIDA`, cualquier escritura de quien en el conjunto solo es ADMIN responde `403 SUSCRIPCION_SUSPENDIDA`; residentes, portería, consejo y demás roles siguen trabajando. Con la suscripción `CANCELADA`, todo el conjunto recibe `403 SUSCRIPCION_CANCELADA`. El control está en las dependencias `obtener_contexto` y `requiere_roles`. Límite conocido: un usuario que además de ADMIN tiene otro rol en el conjunto puede escribir en los endpoints que solo validan ADMIN dentro del caso de uso.
- **Métricas:** conjuntos activos, viviendas de esos conjuntos, suscripciones por estado, ingreso recurrente mensual (la última factura de cada suscripción activa o en mora, la anual dividida en 12), saldo vencido, lo recaudado en el mes y los conjuntos activos sin suscripción.
- **Rutas del frontend:** `/plataforma/tarifas` (versiones de la tarifa y datos de facturación), `/plataforma/suscripciones` (métricas y lista), la sección *Suscripción a tuCasa* en `/plataforma/conjuntos/:id` (crear, periodicidad, condiciones, facturas con su cálculo, pagos, anulación y cancelación) y `/suscripcion` para la administración y los órganos de control (estado y PDF de las facturas). La administración ve un aviso en todas las pantallas cuando la suscripción está en mora o suspendida.
- **Pruebas:** `backend/tests/unit/test_suscripciones.py` (cálculo, periodos y estados) y `backend/tests/api/test_suscripciones.py` (ciclo completo: tarifa, factura, condición, anulación, mora, suspensión, pago y cancelación; prueba negociada y factura anual). E2E en `frontend/e2e/suscripciones.spec.ts`.
- **Revisión del módulo (migración `0028_revision_suscripciones.sql`):**
  - **Anulaciones:** la tarea y cada revisión recorren la cadena de periodos desde el inicio del cobro y facturan todo periodo que ya empezó sin factura vigente. Anular una factura (aunque no sea la última) emite de inmediato otra con **exactamente** el mismo periodo y periodicidad, con la tarifa, las condiciones y las viviendas vigentes; un hueco que dejó una anulación anterior a la corrección se rellena en la siguiente corrida. El comentario de la `0008` («anularla permite emitirla de nuevo») ahora se cumple. Si al anular la suscripción queda al día, no se avisa «Registramos el pago» (no hubo pago); los demás cambios de estado sí se avisan.
  - **Tarea diaria `suscripciones`:** cada suscripción va en su propio punto de guardado (si una falla, se registra en el log y las demás conservan lo hecho). El consecutivo global ya no bloquea la tabla (`LOCK TABLE … SHARE ROW EXCLUSIVE`): usa un candado transaccional (`pg_advisory_xact_lock`) que toman primero, antes de bloquear la suscripción, todos los que pueden emitir (tarea, crear suscripción, condiciones, pagos y anulaciones), así todos toman los candados en el mismo orden y no hay interbloqueos. Los avisos de cambio de estado se devuelven y se envían en otra transacción **después** de confirmar la de la tarea; un aviso que falla no revierte nada. El registro manual de un pago sí avisa en la misma petición (es lo último que hace).
  - **Cancelación:** cancelar la suscripción deja el conjunto inactivo (`conjuntos.activo = false`) en la misma transacción. Las tareas que recorren conjuntos usan solo los activos (facturación automática, intereses de mora, aviso de tasa sobre el tope, informes de recaudo y de transparencia, sorteo de auditores, alertas de control y vigilancia antifraude); la facturación electrónica ya filtraba. Los documentos y correos de un conjunto inactivo no se generan ni se envían, salvo las facturas de suscripción que tuCasa aún le cobra. Las métricas dejan de contarlo. Quien pertenecía al conjunto sigue recibiendo `403 SUSCRIPCION_CANCELADA` (los demás, `404 CONJUNTO_NO_ENCONTRADO`). Desde la migración `0032` el SUPER_ADMIN puede reactivarla si no debe nada (ver «Alta con suscripción y reactivación»). La migración desactiva los conjuntos con la suscripción ya cancelada.
  - **Datos de facturación de tuCasa:** la auditoría guarda el antes y el después de **todos** los campos (incluidas las instrucciones de pago con la cuenta) y la lista de los que cambiaron. Cada factura guarda la foto del emisor al emitirse (`facturas_suscripcion.emisor`, JSONB) y su PDF, aunque se regenere, sale de esa foto. Las facturas anteriores a la migración toman como foto los datos **actuales** (no hay forma de saber los de entonces).
  - **Pagos idempotentes:** una referencia ya registrada con el mismo método (sin distinguir mayúsculas ni espacios) responde `409 PAGO_DUPLICADO`; lo respalda el índice único `pagos_suscripcion_referencia_idx`, que la migración crea solo si no hay referencias repetidas (si las hay, avisa y no altera pagos). La misma referencia con otro método es otro comprobante. En la pantalla, tras registrar un pago se limpia la referencia y el monto queda en el nuevo saldo.
  - **Conjuntos sin suscripción:** las métricas los listan (`sinSuscripcion`) y la pantalla *Suscripciones* los señala con enlace al conjunto, igual que la sección *Suscripción a tuCasa* del conjunto. La decisión que quedaba pendiente se tomó en la migración `0032` (ver abajo).
  - **Consultas del SUPER_ADMIN:** cada consulta de propietarios u órganos de un conjunto desde la plataforma queda en la auditoría del conjunto (`CONSULTAR_PROPIETARIOS_PLATAFORMA`, `CONSULTAR_ORGANOS_PLATAFORMA`, con cuántas personas vio). No va en el control del control (`accesos_datos_sensibles`) porque ese registro es por rol del conjunto y el SUPER_ADMIN no tiene uno.
  - **Días de prueba:** negociar días que dejarían el inicio del cobro antes de hoy (la prueba terminaría antes de ayer) responde `422 PRUEBA_RETROACTIVA`; así no se facturan periodos pasados.
  - **Tiempo real:** `GET /eventos` exige MFA al ADMIN y responde `403 SUSCRIPCION_CANCELADA` como las demás rutas del conjunto (el flujo solo lee, así que la suspensión no lo cambia).
  - **NIT del conjunto:** se compara sin dígito de verificación ni ceros a la izquierda (`900123456-7` y `0900123456` son el mismo, `409 NIT_EXISTENTE`), al crear el conjunto y al cambiarlo en la configuración. El índice único `conjuntos_nit_normalizado_idx` se crea solo si no hay NIT repetidos con esa forma.
  - **Ingreso recurrente:** suma la última factura de las suscripciones activas o en mora; una suspendida no cuenta hasta que pague (antes se sumaba).
  - **Frontend:** `formatearPesos` de las pantallas de suscripción viene del util compartido (`shared/formato`), no de parqueaderos.
  - **Pruebas:** `backend/tests/api/test_revision_suscripciones.py` (reemisión del periodo anulado intermedio y relleno de huecos, sin aviso de pago al anular, punto de guardado de la tarea, aviso que falla sin revertir, cancelación que desactiva el conjunto y salta los intereses, auditoría y foto del emisor en el PDF, pago duplicado, métricas, consultas registradas, prueba retroactiva, SSE y NIT normalizado) y en `frontend/e2e/suscripciones.spec.ts` las métricas con conjuntos sin suscripción y el formulario limpio tras un abono.
- **Alta con suscripción y reactivación (migración `0032_alta_reactivacion_suscripciones.sql`):**
  - **Alta con suscripción:** `POST /plataforma/conjuntos` exige, además de los datos del conjunto, `tarifaId`, `periodicidad` y `fechaInicio`, y crea la suscripción en la misma transacción (con los mismos pasos y validaciones de `crear_suscripcion`: `409 SIN_TARIFA_BASE`, `409 SIN_DATOS_FACTURACION`, `422 INICIO_PASADO`). La tarifa elegida debe ser la versión vigente en la fecha de inicio (`409 TARIFA_NO_VIGENTE`): así el SUPER_ADMIN confirma con qué tarifa y cuántos días de prueba empieza. La suscripción nace en `PRUEBA` con los días de prueba de esa versión (si la versión no da prueba, nace `ACTIVA` y factura desde el primer día, como antes). Si la suscripción no se puede crear, tampoco se crea el conjunto. El alta toma primero el candado de la facturación (orden de la `0028`). Ya no puede existir un conjunto nuevo sin suscripción; los conjuntos que crean las pruebas directamente en la base (el `Escenario`) representan los que ya existían.
  - **Conjuntos que ya existían sin suscripción:** la migración no les crea una (la periodicidad y la fecha de inicio son decisión del SUPER_ADMIN, y una suscripción con inicio en el pasado facturaría periodos atrasados). Se tratan como en prueba desde su fecha de creación: con los días de prueba de la versión de la tarifa vigente ese día o, si entonces no había tarifa, con los *días de gracia sin tarifa* de la tabla `parametros_suscripcion` (una sola fila; valores iniciales en los `DEFAULT` de la migración: 30 días de gracia y aviso 7 días antes; si la fila falta, la aplicación la crea con esos valores). Al terminar, `verificar_acceso` deja a la administración en solo lectura como con `SUSPENDIDA` (`403 SIN_SUSCRIPCION` en las escrituras de quien solo es ADMIN; portería, residentes y órganos siguen operando) hasta que se registre la suscripción, que empieza con su propia prueba desde la fecha de inicio elegida. El SUPER_ADMIN cambia los parámetros en *Tarifa y facturación* (`GET/PUT /plataforma/parametros-suscripcion`, auditado `PARAMETROS_SUSCRIPCION` con el antes y el después).
  - **Avisos de la prueba:** la tarea diaria `suscripciones`, después de revisar las suscripciones, avisa a los ADMIN de cada conjunto sin suscripción cuando a su prueba le quedan menos de los días de aviso (`POR_VENCER`) y cuando termina (`VENCIDA`). Cada aviso sale una sola vez por fecha de fin (tabla `avisos_gracia_suscripcion`; si un cambio de parámetro mueve la fecha, se avisa de nuevo), se registra en un punto de guardado por conjunto y se envía después de confirmar la transacción de la tarea, igual que los cambios de estado. La administración ve el aviso en todas las pantallas y en `/suscripcion` (`graciaHasta`, `graciaPorVencer`, `graciaVencida`); las métricas conservan `sinSuscripcion`, ahora con `creadoEl` y `graciaHasta`, y la sección del conjunto en la plataforma dice hasta cuándo va la prueba.
  - **Reactivación:** `POST /plataforma/suscripciones/{id}/reactivacion` con motivo obligatorio, solo para una suscripción `CANCELADA` (`409 SUSCRIPCION_NO_CANCELADA`). Primero vence las facturas que pasaron su fecha y, si queda alguna vencida con saldo, responde `409 FACTURAS_PENDIENTES` con sus números y saldos en el mensaje: hay que registrar el pago (se puede con la suscripción cancelada) o anular la factura con motivo. Al reactivar: estado `ACTIVA`, el cobro se reanuda hoy (columna `suscripciones.reanudada_desde`, a la que se anclan los periodos) sin cobrar el tiempo cancelado ni prorratear; si una factura vigente ya cubre hoy, el cobro se reanuda al día siguiente de ese periodo (no se cobra dos veces). Si el cobro aún no había empezado (prueba pendiente o inicio futuro), conserva sus fechas y vuelve a `PRUEBA` si la prueba sigue. En la misma transacción `conjuntos.activo = true`, así las tareas periódicas lo retoman (`conjuntos.activos()`); los correos que quedaron `DESCARTADO` mientras estuvo inactivo no se reenvían. Toma el candado de la facturación antes de bloquear la suscripción (orden de la `0028`) y emite enseguida la factura del nuevo primer periodo si ya empezó. Queda en la auditoría (`REACTIVAR_SUSCRIPCION`, con el antes, el después y el motivo) y en el historial `reactivaciones_suscripcion` (con la fecha y el motivo de la cancelación que se deja atrás). El aviso «Suscripción de tuCasa reactivada» a los ADMIN se envía en otra transacción después de confirmar; si falla, no revierte la reactivación.
  - **Frontend:** el diálogo *Nuevo conjunto* pide la fecha de inicio, la tarifa (propone la vigente en esa fecha e indica sus días de prueba) y la periodicidad; sin tarifa base remite a *Tarifa y facturación*. La sección *Suscripción a tuCasa* de un conjunto cancelado tiene el botón **Reactivar** con diálogo de motivo y, si hay facturas pendientes, muestra el mensaje con sus números junto al botón. *Tarifa y facturación* tiene la sección *Conjuntos sin suscripción* con los dos parámetros.
  - **Pruebas:** `backend/tests/api/test_alta_reactivacion_suscripciones.py` (reglas de la gracia y de la reanudación, alta con suscripción en prueba y auditada, alta rechazada sin tarifa, con otra versión, con inicio pasado o sin datos de facturación sin crear el conjunto, solo lectura `SIN_SUSCRIPCION` con la tarifa del día de creación y con el parámetro, avisos una sola vez, reactivación con `FACTURAS_PENDIENTES`, pago, reanudación sin cobrar lo cancelado, conjunto activo, auditoría, aviso y correo descartado que no se reenvía, periodo ya facturado e inicio futuro); `test_plataforma.py` y `test_revision_suscripciones.py` dan de alta con la tarifa. E2E en `frontend/e2e/suscripciones.spec.ts` (alta con tarifa, reactivación con facturas pendientes, aviso de prueba vencida y métricas con la fecha de la prueba) y alineación de la sección de suscripción y de los parámetros en `frontend/e2e/alineacion.spec.ts`.


### Fase 9 — Revisión de fraude con IA

- [x] Habilitación por conjunto desde la plataforma (solo SUPER_ADMIN), con límite mensual de costo y frecuencia; sin relación con planes ni tarifas.
- [x] Motor de reglas y análisis estadístico sobre pagos, extractos, egresos, caja y exoneraciones.
- [x] Integración con Claude en Amazon Bedrock: seudonimización, lectura de soportes PDF e imagen, salidas estructuradas validadas contra esquema, registro de tokens y costo, reintentos.
- [x] Bandeja de señales para consejo y auditor: evidencia, descarte con motivo y conversión en hallazgo; el ADMIN no las ve.
- [x] Conjunto de casos de prueba (fraudes simulados y casos normales) para medir aciertos y falsas alarmas antes de habilitar el módulo en un conjunto real.

**Notas de implementación de la Fase 9:**

- **Módulos:** dominio puro en `domain/fraude.py` (parámetros, periodos, reglas, estadística, priorización de casos para la IA, seudonimización, esquema y validación de la respuesta, costo), puertos `RepositorioFraude`, `AnalizadorIA` y `LectorArchivos` en `domain/puertos_fraude.py`, adaptador SQL en `infrastructure/repositories/fraude.py`, adaptador de Bedrock en `infrastructure/ia/bedrock.py`, casos de uso en `application/fraude.py` y router `api/v1/fraude.py`. Migración `0009_revision_fraude.sql`.
- **Sin valores quemados:** el modelo, la región y los precios por millón de tokens salen de la configuración (`BEDROCK_MODELO`, `BEDROCK_REGION`, `BEDROCK_PRECIO_ENTRADA_USD_MILLON`, `BEDROCK_PRECIO_SALIDA_USD_MILLON`; con modelo los precios son obligatorios). Sin modelo, habilitar responde `409 IA_NO_CONFIGURADA`. Los parámetros del motor tienen valores iniciales en la tabla `habilitaciones_ia` y el SUPER_ADMIN los ajusta por conjunto. Las instrucciones del modelo son una constante versionada (`VERSION_INSTRUCCIONES`), y la versión de las reglas incluye un hash de los parámetros; las dos quedan en cada revisión.
- **Habilitación:** `PUT /plataforma/ia/habilitaciones/{conjunto}` con motivo, límite mensual en USD, frecuencia y, opcionalmente, los parámetros. La primera habilitación avisa al consejo y queda en el historial (`IA_HABILITADA`); los cambios quedan como `IA_ACTUALIZADA` y la deshabilitación (con motivo) como `IA_DESHABILITADA`.
- **Revisiones:** la tarea diaria `revisionesFraude` encola una revisión por conjunto habilitado y periodo (la semana de lunes a domingo anterior o el mes anterior; nunca un periodo que terminó antes de la habilitación). El SUPER_ADMIN puede pedir una fuera del calendario (`409 REVISION_PENDIENTE` si ya hay una pendiente). La tabla `revisiones_ia` es la cola: el worker toma una con `FOR UPDATE SKIP LOCKED` (y retoma las que llevan más de `IA_MINUTOS_ABANDONO` sin latido), la analiza sin transacción abierta y guarda el resultado y todas las señales en otra transacción. Ver «Revisión del módulo (migración `0022`)» en la Fase 16.
- **IA:** reglas y estadística revisan todos los registros; a la IA solo pasan los egresos vigentes del periodo con soporte PDF o imagen, primero los que ya tienen señales y luego los de mayor valor, hasta `max_documentos_ia`. Cada caso es una llamada con el soporte, el comprobante de pago si es legible y un contexto JSON seudonimizado y delimitado (`E1`, `P1`...: sin identificadores internos ni NIT, con el texto libre enmascarado por `enmascarar_pii`; ver sección 6.17). La salida estructurada usa un esquema fijo; se descartan las señales que no lo cumplen o que citan referencias que no se enviaron. Los reintentos los hace el SDK (`BEDROCK_MAX_REINTENTOS`).
- **Costo y fallos:** antes de cada llamada se compara el costo del mes del conjunto con el límite; al alcanzarlo la revisión se detiene (`limite_alcanzado`) y se avisa al SUPER_ADMIN por correo. Si la IA falla después de los reintentos, se rechaza o no termina la respuesta, la revisión queda `FALLIDA` con el error, se guardan las señales de reglas y estadística y también se avisa al SUPER_ADMIN.
- **Señales:** solo las ven el consejo, el auditor del mes y el revisor fiscal (`/senales`); quien no las revisa (incluido quien además es ADMIN del conjunto, según sus membresías reales) recibe `404 VIGILANCIA_NO_DISPONIBLE`, igual que con el módulo apagado. Se toman (`EN_REVISION`), se descartan con motivo o se convierten en hallazgo, que sigue el flujo de la sección 6.14; por eso el consejo puede ser autor de un hallazgo. El SUPER_ADMIN ve el estado, los tokens, el costo y el número de señales de cada revisión, no su contenido. El informe de transparencia muestra si el módulo estuvo activo y cuántas señales se revisaron y se convirtieron.
- **Casos de evaluación:** `python -m app.cli evaluar-fraude --casos archivo.json` mide aciertos y falsas alarmas con un archivo de casos que escribe quien evalúa (con `--con-ia --limite-usd N` también envía a Bedrock los soportes que el caso trae en `soporteArchivo`). El conjunto de pruebas está en `backend/tests/casos_fraude/casos.json` (10 fraudes simulados y 8 casos normales): hoy detecta los 10 sin falsas alarmas.
- **Infraestructura:** `compute.yaml` recibe `BedrockModelo`, `BedrockModeloArn` y los precios; solo con modelo el rol de las tareas recibe `bedrock-mantle:CreateInference` limitado a ese ARN.
- **Limitación conocida:** las fechas de los cobros de parqueadero y del cierre de los turnos de caja se toman en la zona horaria de la sesión de base de datos.
- **Rutas del frontend:** `/plataforma/ia` (estado del modelo, habilitación por conjunto, parámetros, revisión manual y costo de cada revisión) y `/control/senales` (bandeja del consejo y del auditor).
- **Pruebas:** `backend/tests/unit/test_fraude.py` (periodos, validación de la respuesta, costo, seudonimización y el conjunto de casos) y `backend/tests/api/test_fraude.py` (habilitación, revisión con un analizador de pruebas, bandeja, informe, deshabilitación, límite de costo y fallo de la IA). E2E en `frontend/e2e/fraude.spec.ts`.


### Fase 10 — Cierre del MVP

- [x] Pendientes de la Fase 5: KPIs de cartera verificados, conciliación de pagos de parqueadero por llave Bre-B y pruebas unitarias de cartera.
- [x] Cada criterio de la sección 9 verificado con al menos una prueba automática (ver la matriz de verificación).
- [x] Corrección de los criterios que fallaban.

**Notas de implementación de la Fase 10:**

- **Conciliación de parqueadero:** migración `0010_conciliacion_parqueadero.sql`; el pago por llave Bre-B queda `POR_CONCILIAR` hasta que el ADMIN lo cruza con un movimiento del extracto del mismo valor y referencia (`GET/POST /cartera/conciliacion-parqueadero`). En el frontend es la pestaña "Llave Bre-B parqueadero" de Cartera.
- **Arrendatario y familiares:** solo ven las cuentas de cobro desde el periodo en que empezó su arriendo; el propietario y los roles de lectura ven todo. Aplica también a los PDF.
- **Propietario no residente:** no registra, cancela ni responde visitas (`403 NO_RESIDE_EN_UNIDAD`) ni usa la celda de la unidad. Tampoco registra vehículos en ella (`403 SOLO_QUIEN_RESIDE`): en el detalle de la unidad no ve el formulario «Registrar vehículo» sino una nota breve que lo explica.
- **Correo de respaldo:** los avisos a residentes de portería y parqueaderos llegan por correo cuando no hay push; los avisos a guardas siguen solo en la tablet.
- **AUDITOR:** consulta configuración, solicitudes, extractos, movimientos, contabilidad y débitos pendientes; las descargas contables quedan para ADMIN y REVISOR_FISCAL.
- **Factura electrónica rechazada:** el detalle del rechazo (mensaje y errores del proveedor) se guarda y se muestra en Contabilidad.
- **Identidad y recuperación:** la recuperación de contraseña no revela si un correo existe.
- **Sin datos quemados:** `backend/tests/unit/test_sin_datos_quemados.py` recorre el código de producción en cada `pytest`.
- **Limitaciones conocidas:** la prueba E2E de identidad no valida SRP contra un Cognito real; los formatos de extracto de los bancos deben validarse con archivos reales. La integración con el proveedor de facturación electrónica se completó en la Fase 11.

### Fase 11 — Facturación electrónica real con Factus

- [x] Cuenta de Factus por conjunto: credenciales de solo escritura en Secrets Manager, probadas contra la API (token y rangos de numeración) antes de aprobarse.
- [x] Envío de cada factura a la DIAN por medio de Factus, con su número, CUFE y enlace público.
- [x] Rechazos visibles con aviso al ADMIN, corrección del adquiriente y reenvío.
- [x] Reintentos automáticos ante fallas temporales, sin duplicar la factura.
- [x] Anulación con nota crédito, también automática al cancelar una reserva facturada.

**Notas de implementación de la Fase 11:**

- **Migración `0011_facturacion_factus.sql`:**
  - Columnas `factus_*` en `configuracion_contable`.
  - Ciclo de envío en `facturas_electronicas`: referencia única, número, CUFE, enlace, intentos, próximo intento y estado `ANULADA`.
  - Tabla nueva `notas_credito_electronicas`.
- **Configuración (Contabilidad):**
  - Parámetros nuevos: `contabilidad.factus_cuenta` (`{modo, clientId, clientSecret, usuario, contrasena}`; `null` la quita), `contabilidad.factus_rango_factura` y `contabilidad.factus_rango_nota_credito`.
  - El secreto se guarda como `tucasa/<amb>/factus/<conjunto>/<token>`, y la configuración solo muestra el ambiente y una pista del client id.
  - Activar la facturación exige la cuenta.
- **Envío:**
  - El worker (`enviar_facturas_electronicas`) envía un documento a la vez por conjunto: lo toma en una transacción, lo envía sin transacción abierta y guarda el resultado en otra.
  - La referencia (`TC-FE-<id>`) hace el envío idempotente. Una falla de red, un 5xx o un 429 se reintenta con espera creciente (`FACTUS_MAX_MINUTOS_REINTENTO`), y un documento tomado y no cerrado se libera a los `FACTUS_MINUTOS_ABANDONO` minutos.
  - Un rechazo o un documento pendiente en Factus se elimina por referencia, para que no bloquee los siguientes.
- **Adquiriente:**
  - Consumidor final por defecto, o el documento del residente que pagó.
  - El ADMIN puede corregirlo como persona natural o jurídica. El NIT se valida con su dígito de verificación y se envía sin él, que Factus calcula.
- **API:**
  - `POST /contabilidad/facturas/{id}/reenviar` (adquiriente corregido; solo si está rechazada).
  - `POST /contabilidad/facturas/{id}/anular` (motivo): sin enviar si estaba pendiente o rechazada, con nota crédito si estaba aceptada.
  - `POST /contabilidad/facturas/{id}/nota-credito/reenviar`.
- **Prueba de una cuenta real:** `python -m app.cli probar-factus --credenciales cuenta.json` lista los rangos de numeración. Con `--emitir --total N --descripcion "…" --iva P [--rango id]`, además emite una factura de consumidor final en el ambiente de pruebas. El archivo JSON lo escribe quien opera y no se versiona.
- **Infraestructura:** el rol de las tareas puede crear y leer secretos bajo `tucasa/<amb>/factus/*`. `FACTUS_URL_PRUEBAS`, `FACTUS_URL_PRODUCCION` y `FACTUS_TIMEOUT_SEGUNDOS` tienen como valor por defecto las URL públicas de Factus.
- **Frontend:** en Configuración → Contabilidad están la cuenta de Factus y los rangos. En Contabilidad → Facturación electrónica aparecen el número con enlace a la DIAN, el CUFE, el error de rechazo o de reintento y la nota crédito, con las acciones "Corregir y reenviar", "Reenviar nota" y "Anular".
- **Pruebas:**
  - `backend/tests/unit/test_facturacion_electronica.py`: cuerpos, redondeo, interpretación de respuestas, reintentos, rangos, NIT y el adaptador contra un Factus simulado con `httpx.MockTransport`.
  - `backend/tests/api/test_facturacion_electronica.py`: cuenta, envío aceptado, rechazo y reenvío, falla temporal, anulación, nota rechazada, cancelación de reserva y aislamiento entre conjuntos.
  - E2E en `frontend/e2e/facturacion-electronica.spec.ts`.
- **Pendiente de validar con credenciales reales de Factus:** el número de identificación de consumidor final (se usa el del ejemplo de la documentación de Factus) y los códigos de producto. Factus entrega las credenciales del sandbox por solicitud, y esta fase no tuvo acceso a ellas.

### Fase 12 — Pulido visual y accesibilidad (WCAG 2.2 AA)

- [x] Foco de teclado visible en todos los controles, con un anillo de 3 px en el color primario.
- [x] Cada campo con error dice qué corregir, y los formularios se validan al enviar en vez de deshabilitar el botón.
- [x] Menú agrupado por tareas, superpuesto bajo 1024 px, con enlace «Saltar al contenido». «Mi cuenta» es alcanzable a 320 px.
- [x] Portería, el diálogo de visita y el mapa de parqueaderos anuncian sus cambios al lector de pantalla.
- [x] Tablas con desplazamiento propio, cifras alineadas a la derecha y formatos de pesos únicos.
- [x] Modo claro y oscuro según la preferencia del sistema, con microinteracciones que respetan el movimiento reducido.

**Notas de implementación de la Fase 12:**

- **Base global (`styles.scss`, `tailwind.css`, `app.config.ts`):**
  - `mat.strong-focus-indicators` y locale `es-CO`.
  - Clases `tc-titulo-pagina`, `tc-titulo-seccion`, `tc-secundario`, `tc-num`, `tc-tabla-contenedor`, `tc-filtros`, `tc-inactivo` y tonos de pastilla `tc-espera`/`tc-info`.
  - El borde por defecto de Tailwind usa `outline-variant` del tema, no `currentColor`.
- **Formularios (`shared/validacion.ts`):**
  - `<mat-error tcErrorCampo>` toma el mensaje del validador que falla (`mensajeDeValidacion`): obligatorio, correo, longitud, mínimo, máximo, formato o el texto de un validador propio.
  - `ValidarAlEnviar` se aplica a todo `form[formGroup]`: si el formulario es inválido no emite `ngSubmit`, marca los campos y enfoca el primero con error.
- **Avisos:** los errores en snackbar (`AVISO_ERROR`) no se cierran solos y tienen su propio color. Los indicadores de carga tienen nombre accesible.
- **Menú (`layout/navegacion.ts`, `layout/shell.ts`):**
  - Cada entrada declara su `grupo`; `agruparMenu` arma las secciones.
  - Una entrada con subrutas en el menú (`/control`, `/porteria`) se marca activa solo con su ruta exacta.
  - Al navegar, el foco pasa al `h1` de la página, salvo que la pantalla ya haya enfocado un control propio.
- **Tiempo real:**
  - Portería resume la búsqueda en una región `status`, la ficha se cierra y recibe el foco, y la salida bloquea solo su fila.
  - El mapa anuncia las celdas que cambiaron (`resumirCambios`), completa el nombre de cada celda y deja montada la región de alerta.
  - El diálogo de visita anuncia la fase, no la cuenta regresiva.
- **Inicio:** indicadores de igual alto, con la cifra de vencimientos y textos en singular o plural (`contar`). Los accesos rápidos salen del mismo menú según los roles del usuario.
- **Mapa de parqueaderos:** se mantiene la paleta categórica de 8 estados porque los roles de color de M3 no alcanzan para distinguirlos. «En camino» se oscureció a `#b85300` (4,7:1) y «Fuera de servicio» lleva borde punteado.
- **Color (verde más vivo):**
  - Barra superior en `primary` con texto, íconos, selector de conjunto y anillo de foco en `on-primary` (6,5:1).
  - Cada grupo del menú tiene un tono propio, sacado de las paletas M3 de Material: verde para General y Mi hogar, cian para Operación, azul para Comunidad, neutro para Administración, naranja para Finanzas y violeta para Control y para Plataforma. El fondo es el tono 40 diluido al 16 % en la superficie y la tinta es el tono 30 (5,4–5,5:1 medido). `claseGrupo()` da la clase y los mismos tonos se usan en el menú, los indicadores y los accesos rápidos.
  - El contenido va sobre `surface-container-low`, y las tarjetas y los indicadores sobre `surface-container-lowest`.
  - El inicio abre con un saludo según la hora, el nombre del conjunto en primario y la fecha. El indicador de vencimientos cambia a `error-container` cuando hay algo vencido.
  - Sobre el título de cada pantalla, una franja muestra el grupo y el ícono en el tono de su sección. `entradaDeRuta()` busca la entrada del menú de ruta más larga que contiene la URL. Todos los `h1` usan la misma escala (`headline-small`).
  - Los estados vacíos usan `<tc-vacio>` (`shared/vacio.ts`): un ícono y el mensaje en una caja con borde punteado.
- **Sistema visual (`styles.scss`, skill `diseno-web-css-moderno`):**
  - Ajustes rápidos en `:root`: radios (`--tc-radio-*`), sombras en dos capas (`--tc-sombra-1/2`), curva y duraciones de movimiento, y títulos fluidos con `clamp()`.
  - Modo oscuro con `color-scheme: light dark`. Los tonos claros de las paletas verde y cian se mezclan con gris para no verse neón, y en oscuro la barra superior usa el contenedor primario.
  - Cada pantalla entra con un fundido corto (solo opacidad y transformación) y las tarjetas del inicio se levantan al pasar el puntero; nada de esto se anima con `prefers-reduced-motion: reduce`.
  - En el inicio, las grillas se ajustan al espacio real con `auto-fit`/`minmax()`, y la bienvenida usa una container query para llevar la fecha a la derecha cuando cabe.
  - La barra superior queda fija al desplazar el contenido.
  - Selector de tema en la barra superior (Según el sistema, Claro u Oscuro), en `core/tema/tema.service.ts`. La elección se guarda solo en ese navegador y se aplica con `data-tema` en `<html>`, que fija `color-scheme`; el color de la barra del navegador también la sigue.
- **Identidad de los componentes (`styles.scss`, «Identidad de los componentes de Material»):**
  - Tipografía propia alojada en el portal (sin pedirla a Google): Plus Jakarta Sans para títulos y Figtree para el texto, ambas con cifras tabulares. Se instalan con `@fontsource-variable/*` y el service worker las guarda para usarlas sin conexión.
  - Botones, grupos de botones, menús y campos con esquinas de 12 px en lugar de píldoras; etiquetas en seminegrita. Tarjetas y paneles de 16 px, diálogos de 20 px con velo desenfocado.
  - Campos rellenos con borde completo (3:1 o más contra el fondo) que pasa a 2 px primario al enfocar o rojo con error, sin la línea inferior de Material.
  - Pestañas con indicador de 3 px, tablas con encabezado sobre superficie tenue y filas marcadas al pasar, y la entrada activa del menú con una marca a la izquierda.
  - La selección (botón elegido, menú activo) usa `--tc-seleccion`, el primario diluido en la superficie, en vez del contenedor primario de Material, que en esta paleta es casi neón.
  - La barra superior lleva un degradado leve del verde de la marca al cian.
  - Alineación: en cualquier fila con un campo de Material como hijo directo, botones, casillas, grupos de botones y textos se alinean con la caja del campo y toman su altura (`--mat-form-field-container-height`), en vez de centrarse contra el campo más su espacio de ayuda. `alineacion.spec.ts` mide el desfase en portería, PQRS, mantenimientos y el reporte de parqueaderos, a 1280 y 375 px.
  - E2E: `contraste.spec.ts` mide en el navegador 26 pares de colores del tema, en claro y en oscuro, y falla si alguno baja de 4,5:1 (texto) o 3:1 (bordes, barras e íconos).
  - **Campos de archivo (`shared/campo-archivo.ts`, `<tc-campo-archivo>`):** todo adjunto del portal y de la página pública se ve como un campo y no como el botón nativo del navegador: un ícono del tipo de archivo (documento, imagen, cámara u hoja de cálculo), la etiqueta, los formatos aceptados en palabras («Formato: PDF, JPG o PNG», sacado del `accept`) y el botón «Elegir archivo». Acepta arrastrar y soltar, rechaza con un mensaje el archivo de otro formato y, ya elegido, muestra el nombre y el tamaño con «Cambiar» y «Quitar». El `input` nativo sigue debajo con la etiqueta como nombre accesible, así que el teclado y los lectores de pantalla lo usan como cualquier selector; en portería abre la cámara del celular (`capture`). Se usa con `[(archivo)]`; si la pantalla lo vacía (`null`) después de enviar, el selector también se vacía.
- **Reporte de ocupación de parqueaderos (`grafico-uso-hora.ts`):**
  - El uso por hora se dibuja en Canvas, con los ajustes (alto, márgenes, ancho de barras, duración de la animación) al inicio del archivo.
  - El búfer usa `devicePixelRatio` para verse nítido, se redibuja con `ResizeObserver` y las barras crecen con `requestAnimationFrame` (sin animación con movimiento reducido).
  - Los colores se leen del tema en cada dibujo, así que el gráfico cambia con claro u oscuro.
  - Al pasar el puntero o con las flechas se resalta una hora y se muestra su detalle; el lector de pantalla oye la descripción del gráfico y cada hora recorrida, y la tabla «Ver los datos en tabla» sigue disponible.
  - E2E: `reporte-ocupacion.spec.ts` (descripción, recorrido con teclado y tema recordado).
- **Pruebas:**
  - Unitarias: `shared/formato.spec.ts`, `shared/validacion.spec.ts`, `layout/navegacion.spec.ts` y el resumen de cambios del mapa.
  - E2E: `reservas` comprueba que el formulario incompleto no se envía y enfoca la casilla pendiente.

### Fase 13 — Presupuesto anual, ejecución presupuestal y avisos de correspondencia

- [x] Borrador del presupuesto del año a partir de los rubros de las categorías de egreso, más otros ingresos (arriendos, parqueadero de visitantes) que reducen lo que se reparte en cuotas.
- [x] Registro de la aprobación de la asamblea con fecha y acta en PDF. Cada reforma queda como una versión nueva; las anteriores siguen consultables.
- [x] Cuota mensual por unidad según su coeficiente (mayor residuo), comparada con la que se factura hoy.
- [x] Ejecución presupuestal por rubro: presupuesto anual y a la fecha, pagado, comprometido, en trámite, disponible, desviación y estado (en rango, por encima, excedido, sin presupuesto), más el recaudo de cada mes contra lo presupuestado.
- [x] Alerta de control `PRESUPUESTO_EXCEDIDO` al consejo y a los auditores cuando un pago deja un rubro por encima de lo aprobado.
- [x] Avisos de correspondencia: llegada, entrega (con quién la recibió) y recordatorio configurable de lo que sigue en portería.

**Notas de implementación de la Fase 13:**

- **Migración `0012_presupuesto_correspondencia.sql`:** tablas `ingresos_presupuesto` y `presupuestos_aprobados` (gastos e ingresos guardados como copia en JSON, para que la versión aprobada no cambie si después se editan las categorías), el tipo de alerta nuevo, `configuracion_porteria.dias_recordatorio_correspondencia` y `correspondencia.recordado_en`.
- **Dominio (`domain/presupuesto.py`):** `Proyecto` calcula lo que se reparte (gastos menos otros ingresos), la cuota mensual y el aporte al fondo de imprevistos. `ejecutar()` reparte el presupuesto en 12 meses (los pesos sobrantes van a los primeros) y compara contra lo pagado hasta el mes de corte; las categorías con gasto y sin rubro salen al final como «sin presupuesto».
- **Quién ve qué:** la administración, el consejo, los auditores y el revisor fiscal ven el borrador, las cuotas por unidad y la ejecución contra el borrador mientras no haya aprobación. Los propietarios ven las versiones aprobadas, el acta y la ejecución solo cuando la asamblea ya aprobó. Solo la administración edita los otros ingresos y registra aprobaciones.
- **Lo que no hace la aprobación:** registrar el presupuesto aprobado **no cambia** la cuota que se factura. Ese cambio sigue pasando por Configuración › Cartera (y por el consejo si el conjunto está en operación); la pantalla avisa cuando la cuota vigente difiere de la aprobada.
- **Ejecución:** lo pagado se toma por `fecha_pago` de los egresos; lo comprometido son los egresos aprobados sin pagar y lo que está en trámite, los que esperan la votación del consejo; lo que aún no se paga cuenta en el año de su fecha o, si ese año ya pasó, en el año en curso, que es donde se pagará. La alerta `PRESUPUESTO_EXCEDIDO` bloquea la categoría antes de sumar, así dos pagos simultáneos no la evaden. El recaudo por mes sale de las cuentas de cobro.
- **Correspondencia:** `recordar_correspondencia` corre en las tareas periódicas (`correspondenciaPendiente`), agrupa por unidad y marca `recordado_en` para no repetir el aviso antes de tiempo.
- **Frontend:** pantalla `/presupuesto` (grupo Finanzas) con pestañas Ejecución, Borrador y aprobación, y Cuotas por unidad. La barra de cada rubro marca lo presupuestado a la fecha.
- **Pruebas:**
  - Unitarias: `backend/tests/unit/test_presupuesto.py` (reparto en meses, estados y rubros sin presupuesto).
  - API: `backend/tests/api/test_presupuesto.py` (borrador, ingresos, aprobación, reforma y alerta) y la entrega y el recordatorio en `backend/tests/api/test_porteria.py`.
  - E2E: `frontend/e2e/presupuesto.spec.ts` y la fila de otros ingresos en `alineacion.spec.ts`.

### Fase 14 — Radicación de facturas electrónicas y cuentas de cobro de proveedores

- [x] Radicación de la factura electrónica con el XML o el ZIP que entrega la DIAN (`AttachedDocument`): número, fechas, valor, IVA, CUFE y concepto salen del documento, no se digitan.
- [x] Radicación de cuentas de cobro (proveedores no obligados a facturar) con el PDF o la foto firmada y los datos digitados.
- [x] Validaciones: la factura está validada por la DIAN, el adquiriente es el NIT del conjunto, el emisor es un proveedor registrado, no se radica dos veces el mismo número o CUFE, moneda COP.
- [x] Enlace por proveedor para que radique sin cuenta en tuCasa y vea en qué va cada documento (recibido, en trámite, pagado, devuelto). Se puede enviar por correo y revocar.
- [x] Bandeja de radicados con vencimientos, descarga del PDF y del XML, devolución con motivo (con correo al proveedor) y creación del egreso en borrador con el documento como soporte.
- [x] Aviso a la administración de las facturas radicadas que están por vencer (días configurables).

**Notas de implementación de la Fase 14:**

- **Migración `0013_radicacion_proveedores.sql`:** tablas `enlaces_radicacion` y `radicados_proveedor`, índices únicos parciales (número y CUFE por conjunto mientras no esté devuelto; un enlace vigente por proveedor; un radicado por egreso) y `configuracion_egresos.dias_aviso_vencimiento` (0 a 30, 0 = no avisar).
- **Lectura del XML (`infrastructure/facturacion/lector_dian.py`):** `LectorFacturaDian` acepta XML o ZIP (máximo 20 entradas, un solo XML, PDF opcional y límites de tamaño) y lee con `defusedxml` sin DTD. Del `AttachedDocument` exige la respuesta de la DIAN con código 02 para el mismo CUFE de la factura (96 caracteres hexadecimales); el `Invoice` suelto no trae esa prueba, así que solo lo radica la administración y el enlace público del proveedor lo rechaza (`FACTURA_SIN_VALIDACION_DIAN`). Los NIT se comparan sin dígito de verificación.
- **Enlaces:** el token (`secrets.token_urlsafe(32)`) solo se muestra al crearlo; en la base queda su hash SHA-256. Crear uno nuevo revoca el anterior. Un enlace admite hasta 30 radicaciones en 24 horas (el conteo bloquea el enlace, así que las peticiones simultáneas no pasan juntas el límite), y la página pública solo muestra el nombre del conjunto y los documentos de ese proveedor.
- **Egreso desde un radicado:** la administración elige categoría y medio de pago; el resto sale del documento. Si el egreso se anula, el documento vuelve a la bandeja.
- **Corrección:** la restricción de `egresos` que obligaba a que solo los borradores no tuvieran `enviado_en` impedía anular un borrador; la migración la reemplaza por dos restricciones equivalentes que sí lo permiten.
- **Recordatorio:** `avisar_vencimientos` corre en las tareas periódicas (`documentosRadicadosPorVencer`) y marca cada documento avisado para no repetir.
- **Frontend:** pantalla `/radicacion` «Facturas de proveedores» (grupo Finanzas) con pestañas Bandeja, Radicar y Enlaces de proveedores, y la página pública `/radicar/:token`.
- **Pendiente de validar con el contador:** el documento soporte de adquisiciones a no obligados a facturar (resolución DIAN) no se genera; hoy la cuenta de cobro queda como soporte del egreso.
- **Pruebas:**
  - Unitarias: `backend/tests/unit/test_radicacion.py` (lectura del XML y del ZIP, validaciones y errores).
  - API: `backend/tests/api/test_radicacion.py` (flujo de la administración, enlace del proveedor, egreso, anulación, recordatorio y revocación).
  - E2E: `frontend/e2e/radicacion.spec.ts` y la fila de enlaces en `alineacion.spec.ts`.

### Fase 15 — Asambleas de copropietarios

- [x] Convocatoria de asambleas ordinarias y extraordinarias, presenciales, virtuales o mixtas, con orden del día, lugar o enlace de la videollamada, sistema de votación del reglamento y límite de poderes por persona. La ordinaria se convoca con 15 días de anticipación (art. 39 Ley 675). Aviso por push y correo a los propietarios.
- [x] Poderes: el propietario da poder desde la app por cualquiera de sus unidades (si el apoderado tiene cuenta en el conjunto, vota desde la app); la administración registra los poderes en papel con el documento firmado. Se dan y revocan solo antes de instalar la reunión.
- [x] Asistencia: cada propietario o apoderado registra su llegada y su retiro en la reunión virtual; la mesa registra a quien llega al salón y a quien se retira. Queda la historia completa de llegadas y retiros.
- [x] Quórum en tiempo real por coeficiente (más del 50 %, art. 45), con barra en vivo para todos.
- [x] Votaciones preparadas por la administración, abiertas solo con quórum, con mayoría simple o calificada del 70 % (art. 46), voto por coeficiente o por unidad, conteo en vivo y constancia del quórum al abrir y al cerrar cada votación. Un voto por unidad que no se cambia.
- [x] Asamblea sin quórum y segunda convocatoria, que decide con al menos dos propietarios o apoderados distintos (art. 41).
- [x] Recordatorio a los propietarios 24 horas antes, cancelación con motivo y acta firmada en PDF adjunta al cerrar.
- [x] Sección «Reglamento» de la configuración (espera antes de declarar sin quórum, sistema de votación y límite de poderes por defecto, años de retención de los poderes escaneados) y retención de las copias escaneadas: después del plazo de impugnación solo las descarga el ADMIN con auditoría, y al vencer la retención se borran.

**Notas de implementación de la Fase 15:**

- **Migración `0014_asambleas.sql`:** tablas `asambleas`, `poderes_asamblea`, `asistencias_asamblea`, `votaciones_asamblea` y `votos_asamblea`. Las restricciones guardan la coherencia de cada estado (fechas, motivo, acta, segunda convocatoria) y los índices únicos parciales impiden dos asambleas en curso, dos poderes vigentes por unidad, dos asistencias abiertas por unidad, dos votaciones abiertas y dos votos por unidad.
- **Dominio (`domain/asambleas.py`):** `quorum` y `resultado` son funciones puras. El quórum siempre se mide por coeficiente; el peso del voto sigue el sistema del reglamento. La mayoría simple es más de la mitad de lo representado en la votación; la calificada es al menos el 70 % del total del conjunto.
- **Reglas:** la reunión se instala desde una hora antes de la convocada; solo se declara sin quórum una primera convocatoria en curso que no tiene quórum ni votaciones; no se cierra con una votación abierta. Una persona no recibe más poderes que el límite ni se da poder a sí misma. La segunda convocatoria se liga a la primera sin quórum (una por asamblea).
- **Tiempo real:** cada cambio publica el evento `ASAMBLEA` y las pantallas se recargan; el aviso de instalación va solo a las reuniones virtuales y mixtas.
- **Recordatorio:** la tarea periódica `asambleasProximas` avisa una vez a los propietarios de las asambleas que empiezan en las próximas 24 horas.
- **Quién ve qué:** la administración, el consejo, los auditores y el revisor fiscal ven todo (poderes, asistencia y votos de cada unidad). El propietario y el apoderado ven el quórum, el conteo y lo de sus unidades. Los arrendatarios y familiares reciben `403`.
- **Frontend:** pantalla `/asambleas` «Asambleas» (grupo Comunidad) y el detalle `/asambleas/:id` con la convocatoria, el quórum, tus unidades y las pestañas Votaciones, Poderes y Asistencia.
- **Límites conocidos:** la videollamada es externa (tuCasa guarda el enlace, no transmite); el acta se redacta fuera y se adjunta firmada; la asistencia virtual se cierra cuando la persona se retira (no hay latido de conexión); el plazo de la segunda convocatoria (art. 41: tercer día hábil) no se calcula, la administración lo fija.
- **Revisión del módulo (migración `0027_revision_asambleas.sql`):**
  - **Mesa y app:** cada asistencia guarda su origen (`APP` o `MESA`). La mesa solo registra votos de las asistencias que ella registró en el salón (`409 ASISTENCIA_DESDE_LA_APP`) y sus votos y asistencias no quedan a nombre de ningún usuario (`usuario_id` nulo; `registrado_por` dice quién los anotó). En una reunión virtual la mesa no registra llegadas (`409 ASAMBLEA_VIRTUAL`). La mesa retira una asistencia hecha desde la app solo con motivo (`POST /asambleas/{id}/asistencias/{unidadId}/retiro`, `400 MOTIVO_REQUERIDO`), que queda en la asistencia y en la auditoría. «Retirarme» solo cierra lo que la persona registró desde la app.
  - **Hora convocada:** desde una hora antes solo se instala la reunión y se registra la llegada; abrir votaciones y declarar sin quórum exige haber llegado a la hora convocada (`409 ANTES_DE_LA_HORA`). La espera antes de declarar sin quórum la guarda cada asamblea al convocarse, tomada de la sección «Reglamento» (migración 0033, ver abajo).
  - **Cierre de votaciones:** al abrir y al cerrar se guardan lo representado y el total de la copropiedad (unidades y coeficientes). Los resultados y porcentajes de una votación cerrada se calculan solo con lo guardado. Si al cerrar no hay quórum para decidir, la votación queda «sin quórum al cierre» (`sinQuorumAlCierre`) y no adopta decisión. La base de la mayoría nunca es menor que el peso de los votos emitidos (los votos de unidades que se retiraron antes del cierre siguen contando).
  - **Segunda convocatoria:** cuenta personas distintas, no unidades: la cuenta de quien se conecta desde la app (o su documento) y el documento del apoderado o del asistente en el salón (la mesa lo pide en segunda convocatoria, `400 FALTA_DOCUMENTO_ASISTENTE`). Copia de la primera el tipo, el orden del día, el sistema de votación, el límite de poderes, la tolerancia del quórum y la retención de los poderes escaneados (no se pueden cambiar). El sistema de votación y el límite de poderes de la primera convocatoria arrancan con los de la sección «Reglamento» (migración 0033, ver abajo).
  - **Poderes:** el documento del apoderado se guarda y se compara solo con letras y números, igual que en la vigilancia antifraude. Un poder en papel se valida completo antes de subir la copia escaneada. La consulta del documento firmado por un consejero, auditor o revisor fiscal queda en el control del control (`PODER_ASAMBLEA`). `apoderadoTieneCuenta` solo se muestra a la administración (`null` para los demás). La retención y el borrado de las copias escaneadas se resolvieron en la migración 0033 (ver abajo).
  - **Acta e inmutabilidad:** el acta se adjunta una sola vez (`409 ACTA_YA_ADJUNTA`; una corrección se aprueba como acta nueva en la siguiente asamblea) y la auditoría guarda `archivoId` y `hashSha256`. Disparadores en la base impiden cambiar o borrar votos, votaciones cerradas, asistencias cerradas y el acta adjunta.
  - **Recordatorio:** las asambleas se toman con `FOR UPDATE SKIP LOCKED` y cada una se marca (`recordada_en IS NULL … RETURNING`) y se avisa en su propio punto de guardado; no se recuerda una asamblea convocada con menos de 24 horas de anticipación.
  - **Avisos y acceso:** el aviso «Empezó la asamblea» llega también a los apoderados con poder vigente y cuenta en el conjunto. `GET /asambleas` responde `403` a quien no es propietario, órgano de control ni apoderado. En la app, el voto en bloque se confirma antes de enviarse y se puede votar distinto por cada unidad.
  - **Vigilancia antifraude:** el retiro marcado por el cierre de la asamblea (o la declaratoria sin quórum) se guarda como `retirada_por = 'CIERRE'` y no cuenta para el «quórum de paso» de `VOTACION_ATIPICA`.
  - **Datos existentes:** el origen de las asistencias anteriores se deduce (MESA si quien la registró no es quien asiste) y su cierre también (CIERRE si coincide con la hora de cierre de la asamblea); las votaciones abiertas o cerradas antes de la migración se rellenan con el total **actual** de unidades activas y coeficientes del conjunto, porque no hay forma de saber el de entonces; la marca «sin quórum al cierre» de las votaciones ya cerradas queda en falso (no se reinterpretan decisiones pasadas); los documentos de apoderado se normalizan.
- **Reglamento y retención de los poderes escaneados (migración `0033_reglamento_poderes.sql`):**
  - **Sección «Reglamento» de la configuración** (`reglamento.*`, pestaña «Reglamento» en `/admin/configuracion`). La propone la administración y, en operación, la aprueba el consejo como cualquier sección del motor de la Fase 2; la auditoría de la solicitud guarda el antes y el después de cada parámetro. Parámetros:
    - `minutos_tolerancia_quorum`: espera después de la hora convocada antes de declarar la asamblea sin quórum. Va de 0 a 120 y por defecto es 0.
    - `sistema_votacion`: sistema de votación por defecto, `COEFICIENTE` (por defecto) o `UNIDAD`.
    - `max_poderes`: poderes por apoderado por defecto, de 1 a 100. Por defecto es nulo, que significa sin límite.
    - `anios_retencion_poderes`: años de retención de los poderes escaneados, de 1 a 20. Por defecto son 10.
  - **Valores por defecto:** no están en el código. Los pone la tabla `configuracion_reglamento`: la migración crea la fila de cada conjunto existente y el disparador `conjuntos_configuracion_reglamento` la de cada conjunto nuevo (como `configuracion_zonas` en la 0026).
  - **Convocatoria prellenada:** en la primera convocatoria, si no llega `sistemaVotacion` (o llega `null`) o no llega `maxPoderes`, se toman del reglamento. Un `maxPoderes: null` enviado expresamente es «sin límite» para esa asamblea. El formulario pide `GET /asambleas/reglamento` (solo ADMIN) y arranca con esos valores, que la administración puede ajustar para la asamblea. Los valores quedan copiados en la asamblea: un cambio posterior del reglamento no la cambia. La segunda convocatoria sigue copiando los de la primera.
  - **Reglas copiadas a cada asamblea:** al convocar, la asamblea guarda también `minutos_tolerancia_quorum` y `anios_retencion_poderes` del reglamento vigente (columnas de `asambleas`); la segunda convocatoria los copia de la primera. Un cambio posterior del reglamento solo aplica a las asambleas que se convoquen después. `AsambleaSalida` los trae como `minutosToleranciaQuorum` y `aniosRetencionPoderes`, y el detalle de la asamblea los muestra en «Convocatoria».
  - **Tolerancia del quórum:** reemplaza la constante `MINUTOS_TOLERANCIA_SIN_QUORUM`. Antes de la hora convocada, declarar sin quórum responde `409 ANTES_DE_LA_HORA`. Pasada la hora pero dentro de la tolerancia que guardó la asamblea, responde `409 TOLERANCIA_SIN_QUORUM` con los minutos que faltan.
  - **Plazo de impugnación:** según la Ley 675 de 2001, art. 49, las decisiones se impugnan dentro de los dos meses siguientes a la comunicación o publicación del acta, con el trámite del Código General del Proceso, art. 382. En tuCasa es la constante legal `MESES_IMPUGNACION = 2` y no un parámetro del reglamento, porque el conjunto no puede acortarla. El plazo se cuenta desde que la administración adjunta el acta (`acta_adjuntada_en`, que fija `POST /asambleas/{id}/acta` con el reloj del servidor y no se puede cambiar: lo impide el mismo disparador que protege el acta). Si la asamblea no tiene acta (también las declaradas sin quórum o canceladas, que no la llevan), el plazo no ha empezado y `escaneosSoloAdminDesde` es `null`.
    - Mientras corre (o no ha empezado), rigen las reglas de siempre: ven la copia la administración y los órganos de control, y la consulta de un consejero, auditor o revisor fiscal queda en el control del control (`PODER_ASAMBLEA`).
    - Vencido, solo la administración descarga la copia: los demás reciben `403 ESCANEO_SOLO_ADMIN`. Cada descarga queda en `audit_log` como `PODER_ESCANEO_DESCARGADO`, con la asamblea y la unidad.
  - **Retención:** la tarea periódica `poderesDepurados` toma las asambleas terminadas cuya `fecha_hora` más los años de retención que guardó la asamblea al convocarse ya pasó. En cada asamblea:
    - Borra la copia escaneada de los poderes en papel: el objeto de S3 con el almacén y la fila de `archivos`, igual que la anonimización de emprendimientos.
    - Borra el documento del apoderado de todos sus poderes, incluidos los dados desde la app.
    - Marca `depurado_en` en el poder y `poderes_depurados_en` en la asamblea.
    - Deja en la auditoría `PODERES_DEPURADOS`, con el número de copias borradas.

    Cada asamblea va en su propio punto de guardado y se toma con `FOR UPDATE SKIP LOCKED`. Si S3 falla, se revierte solo esa asamblea, que se reintenta en la siguiente ejecución.
  - **Qué se conserva:** queda la constancia de que la unidad votó por poder: el poder (`poder_id`, unidad, fechas), la asistencia con `representacion = APODERADO` y los votos. Los disparadores de inmutabilidad de asistencias y votos no se tocan.
  - **El nombre del apoderado se conserva:** es la evidencia que permite cruzar el poder con el acta firmada, que el conjunto guarda de forma permanente y ya nombra a los apoderados. El documento de identidad, en cambio, es el dato que permite identificar a la persona fuera de la asamblea y por eso se borra. La asistencia de un apoderado en el salón no guarda su documento (`asistente_documento` solo se pide al propietario), así que no hay nada más que borrar.
  - **Vigilancia antifraude:** los poderes depurados se agrupan por su propio identificador y no por documento.
  - **API:** `PoderSalida` trae `estadoEscaneo`, que vale `DISPONIBLE`, `SOLO_ADMIN`, `ELIMINADO` o `null` si el poder se dio desde la app. `apoderadoDocumento` puede ser `null`. `enPapel` ahora se deduce de que el poder no lo otorgó nadie desde la app, así que sigue siendo cierto después de borrar la copia. `DetalleAsambleaSalida.escaneosSoloAdminDesde` indica cuándo vence el plazo de impugnación (`null` sin acta), `AsambleaSalida.actaAdjuntadaEn` cuándo se adjuntó el acta y `AsambleaSalida.poderesDepuradosEn` cuándo se depuraron los poderes. Una descarga de una copia ya borrada responde `404 ESCANEO_ELIMINADO`.
  - **Frontend:** la tarjeta «Convocatoria» del detalle muestra la espera para declarar sin quórum y la retención de los poderes escaneados de esa asamblea. La pestaña Poderes dice cuándo vence el plazo de impugnación o, si falta el acta, que empieza cuando se adjunte. Por cada poder muestra «Ver poder» (para el ADMIN después del plazo, con la nota de que la descarga queda registrada), «Solo la administración» o «Copia borrada». Si el documento se borró, muestra «Documento borrado por retención».
  - **Datos existentes y despliegue:** la migración crea la fila del reglamento de cada conjunto con los valores por defecto, que equivalen al comportamiento anterior: tolerancia 0, el sistema de votación y el límite que traía el formulario, y 10 años. Las asambleas existentes toman la tolerancia y la retención del reglamento de su conjunto (los valores por defecto), y las que ya tienen acta toman como `acta_adjuntada_en` el `subido_en` del archivo del acta. No toca los poderes. La primera ejecución de la tarea depura las asambleas de hace más de 10 años, si las hay.
  - **Pruebas:**
    - `backend/tests/api/test_reglamento_poderes.py`:
      - La sección con sus valores por defecto, sus rangos y la aprobación del consejo con el antes y el después.
      - La convocatoria prellenada y ajustada, la tolerancia que guardó la asamblea (un cambio posterior del reglamento no la afecta) y la segunda convocatoria que copia la primera, reglas incluidas.
      - Sin acta el plazo no vence aunque pase más de un año; con el acta adjunta hace más de dos meses, el escaneo solo para el ADMIN con la descarga auditada.
      - La depuración con los años de cada asamblea (cambiar el reglamento después no la adelanta ni la atrasa) y la constancia del voto por poder.
      - Un punto de guardado por asamblea cuando S3 falla.
    - `backend/tests/api/test_asambleas.py`: la fecha del acta tampoco se puede cambiar en la base.
    - `backend/tests/unit/test_asambleas.py`: suma de meses y estado del escaneo con el plazo desde el acta.
    - `frontend/e2e/asambleas.spec.ts`: la convocatoria con los valores del reglamento, el escaneo según el rol, el plazo sin acta con las reglas de la asamblea en el detalle y la pestaña «Reglamento».
    - `frontend/e2e/alineacion.spec.ts`: la pestaña «Reglamento», el detalle con las reglas de la asamblea y los poderes en cada estado.
- **Pruebas:**
  - Unitarias: `backend/tests/unit/test_asambleas.py` (quórum, segunda convocatoria por personas distintas, mayorías, pesos, sin quórum al cierre, base mínima, totales guardados, documento normalizado y retiro por cierre en la vigilancia).
  - API: `backend/tests/api/test_asambleas.py` (flujo completo con poderes, mesa, votos y acta; hora convocada; votos de la mesa solo en el salón; acta única e inmutabilidad; totales guardados; sin quórum, segunda convocatoria que copia la primera y cuenta personas, cancelación y recordatorio; reunión virtual con apoderado, sin quórum al cierre y retiro con motivo).
  - E2E: `frontend/e2e/asambleas.spec.ts` (incluye confirmación del voto, voto distinto por unidad, mesa sin asistencias remotas, retiro con motivo y `403` de la lista) y la fila de poderes, asistencia y votaciones en `alineacion.spec.ts`.

### Fase 16 — Vigilancia antifraude con IA (complemento oculto)

- [x] Construida, **apagada y oculta** por defecto en cada conjunto. Apagada, nada aparece para el ADMIN, el consejo, los auditores, el revisor fiscal ni los propietarios: ni menú, ni pantallas, ni avisos, ni menciones en los informes. Las rutas del conjunto responden `404 VIGILANCIA_NO_DISPONIBLE`.
- [x] Solo el SUPER_ADMIN la enciende o la apaga desde la consola de plataforma («Vigilancia con IA»), con motivo, fecha y tope mensual de costo. Cada cambio queda en la bitácora (solo inserción). El ADMIN no la enciende, no cambia sus parámetros y no ve las señales en revisión.
- [x] Encendida, la bandeja «Señales de riesgo» aparece solo para el consejo, el auditor del mes y el revisor fiscal, y el informe de transparencia incluye su resumen.
- [x] Tope mensual: al alcanzarlo las revisiones se pausan, se registra la pausa una vez por mes y se avisa solo al SUPER_ADMIN. La consola muestra el consumo por conjunto y por mes para cobrarlo.
- [x] Ninguna señal se borra: se cierra con la respuesta y quién la revisó.
- [x] Nuevos detectores sobre la arquitectura de la Fase 9 (puerto, adaptador Bedrock, cola y worker):

| Qué vigila | Señal | Origen |
|---|---|---|
| Sobrecostos frente al contrato vigente o al contrato anterior del mismo proveedor | `SOBRECOSTO_CONTRATO` | Regla |
| Sobrecostos frente al mismo servicio en otros meses (mediana del proveedor y la categoría, mínimo 3 registros) | `SOBRECOSTO_HISTORICO` | Estadística |
| Categorías que superan su presupuesto aprobado | `PRESUPUESTO_SOBREEJECUTADO` | Regla |
| Concentración de pagos en un proveedor que antes no la tenía | `CONCENTRACION_PROVEEDOR` | Estadística |
| Proveedor cuyo NIT coincide con el documento de alguien de la administración, la portería o el consejo | `PROVEEDOR_VINCULADO` | Regla |
| Contrato por encima del umbral de unanimidad con menos cotizaciones que las exigidas (o sin registrarlas) | `CONTRATO_SIN_COTIZACIONES` | Regla |
| Proveedor nuevo con NIT reciente y compras partidas | `PROVEEDOR_NUEVO_PAGO_ALTO`, `FRACCIONAMIENTO` (Fase 9) | Estadística |
| Soportes radicados (Fase 14) repetidos o reutilizados, factura fechada después del pago, valor distinto al del egreso | `SOPORTE_REPETIDO`, `FACTURA_POSTERIOR_AL_PAGO`, `SOPORTE_NO_COINCIDE` | Regla |
| Soporte alterado o concepto que no corresponde a lo que el proveedor suele cobrar (la IA lee el PDF o XML radicado) | `CONCEPTO_NO_CORRESPONDE` | IA |
| Efectivo entregado en caja sin una consignación en el extracto | `EFECTIVO_SIN_CONSIGNAR` | Estadística |
| Exoneraciones repetidas | `EXONERACIONES_CONCENTRADAS` (Fase 9) | Estadística |
| Urgencias frecuentes | `URGENCIAS_FRECUENTES` | Estadística |
| Pagos en efectivo o a proveedores que radican factura electrónica sin el radicado correspondiente | `PAGO_SIN_SOPORTE` | Regla |
| Cambios aplicados en la cuenta de recaudo, las tarifas o la tasa de mora (alta si la llave Bre-B queda a nombre de un NIT distinto al del conjunto) | `CAMBIO_SENSIBLE` | Regla |
| Poderes de asamblea concentrados en allegados (ADMIN, GUARD o consejo, o el NIT de un proveedor) | `PODERES_CONCENTRADOS` | Regla |
| Votos de la mesa concentrados en una sola persona, o quórum que aparece solo durante una votación | `VOTACION_ATIPICA` | Estadística |

**Notas de implementación de la Fase 16:**

- **Migración `0015_vigilancia_antifraude.sql`:** parámetros `pct_sobrecosto` (60 % por defecto) y `min_cotizaciones` (2) en `habilitaciones_ia`; tabla `bitacora_vigilancia_ia` con trigger de solo inserción y una pausa por conjunto y mes; trigger `senales_riesgo_sin_borrado` (no se borra ninguna señal y una cerrada no cambia); columna `cotizaciones` en `contratos_proveedor`. Las habilitaciones anteriores pasan a la bitácora como su activación.
- **Datos mínimos y seudonimizados (Ley 1581):** las cifras salen de la base de datos y las comparaciones de documentos (NIT del proveedor contra documentos de la administración, apoderados) se hacen en SQL; ningún documento de persona sale de la base. El apoderado se identifica con una clave opaca. La IA solo lee los documentos, clasifica y redacta.
- **Visibilidad:** `GET /senales/disponibilidad` responde `404` si está apagada o si quien consulta no revisa señales (primero se mira el rol, así la respuesta no revela si está encendida); encendida y para quien revisa, `{"puedeRevisar": true}`. El menú y la ruta `/control/senales` (guard `vigilanciaGuard`) dependen de esa respuesta. Los informes guardados se sirven sin `control.revisionFraude` mientras esté apagada.
- **Consola del SUPER_ADMIN:** activación con tope, frecuencia y parámetros (incluidos los nuevos), estado «Pausada por tope», bitácora del conjunto (`GET /plataforma/ia/habilitaciones/{id}/bitacora`) y consumo por mes (`GET /plataforma/ia/consumo?meses=N`).
- **Pausa:** con el tope del mes alcanzado, la tarea diaria `revisionesFraude` igual encola la revisión (reglas y estadística no cuestan) y el worker no llama a la IA; la revisión queda con `limite_alcanzado`. La pausa se registra una vez por mes y se avisa por correo solo al SUPER_ADMIN.
- **Revisión del módulo (migración `0022_revision_fraude.sql`):**
  - **Gasto y reintentos:** cada llamada a Bedrock suma tokens, costo, documento leído, egreso leído (`egresos_leidos`) y señales pendientes (`senales_ia`) en una transacción corta, y renueva el latido (`latido_en`). Una revisión sin latido por `IA_MINUTOS_ABANDONO` se retoma hasta `IA_MAX_INTENTOS` veces (3 por defecto); después queda `FALLIDA` (con las señales de la IA ya pagadas) y se avisa al SUPER_ADMIN. El cierre solo aplica si la revisión sigue `EN_PROCESO` en el mismo intento: un worker atrasado no la pisa ni choca, y su gasto ya quedó contado. Los avisos del cierre van en un punto de guardado: si fallan, el resultado queda guardado.
  - **Calendario:** cada conjunto se programa en su propio punto de guardado. Encola como máximo una revisión por conjunto y día: el último periodo si no tiene ninguna revisión (salvo canceladas); si no, el periodo más antiguo cuya última revisión quedó `FALLIDA` (hasta `IA_MAX_INTENTOS` fallas por periodo y esperando tantos días como fallas lleve) o detenida por el tope, cuando vuelve a haber presupuesto (mes nuevo o tope más alto). El reintento no relee los soportes ya leídos del periodo y no repite señales que otra revisión del calendario del mismo periodo ya guardó. Las fallidas, canceladas y detenidas por el tope ya no ocupan el índice único del periodo. No hay ciclo infinito: las fallas tienen tope y los reintentos por tope solo corren con presupuesto y avanzan sobre soportes no leídos.
  - **Apagado:** `CANCELADA` es un estado nuevo de la revisión. Antes de cada llamada se confirma, en una transacción corta, que el módulo sigue encendido.
  - **Involucrados:** `senales_riesgo.involucrados` (`uuid[]`) guarda a las personas del conjunto que la señal involucra (proveedor vinculado, poderes concentrados en alguien de la administración, quien registró la mayoría de votos de la mesa, quien anuló, exoneró o cerró caja). No aparece en la API. El cambio sensible de configuración aún no marca involucrados.
  - **Pagos:** se cargan desde `min(inicio del historial, inicio del periodo − dias_sin_movimiento)`, así la regla de pagos sin movimiento ve todos los que mira aunque el historial sea más corto.
- **Contratos:** el formulario registra las cotizaciones recibidas; un contrato sin el dato cuenta como sin cotizaciones.
- **Límites conocidos:** los descuentos en cartera no existen en el modelo, así que solo se vigilan las exoneraciones de parqueadero; el PDF de un informe ya enviado por correo no se puede retirar.
- **Pruebas:**
  - Unitarias: `backend/tests/unit/test_fraude.py` con `tests/casos_fraude/casos.json` (casos anonimizados: 23 aciertos de 23, sin falsas alarmas).
  - API: `backend/tests/api/test_vigilancia.py` (apagada = `404` para todos los roles y sin mención en informes, bitácora inmutable, pausa por tope y consumo, señales sin borrado, proveedor vinculado comparado en la base) y la lectura de asambleas en `test_asambleas.py`.
  - Revisión del módulo: `backend/tests/unit/test_fraude_revision.py` (enmascarado de datos personales, contexto sin NIT ni explicaciones, datos que no cierran la etiqueta, referencias de otra llamada, gasto por llamada, parada al apagar, reintento sin releer, casos sin señal de la IA, involucrados, ADMIN con suscripción suspendida, rango de pagos) y `backend/tests/api/test_fraude_revision.py` (caída del worker con gasto guardado y reintento, intentos agotados, cierre de un worker atrasado, apagado que cancela y detiene, consejero involucrado, calendario con punto de guardado, tope, reintentos acotados y rerun por presupuesto).
  - E2E: `frontend/e2e/fraude.spec.ts` (apagada no aparece para ningún rol, el revisor fiscal la ve encendida, consola con bitácora y consumo) y la fila de la consola y la bandeja en `alineacion.spec.ts`.

### Fase 17 — Comercio vecinal: tiendas cercanas y emprendimientos

- [x] Emprendimientos del conjunto y del vecindario sin costo: publicación con consentimiento y declaración de cumplimiento, aprobación del ADMIN, número de unidad oculto por defecto y contacto directo. La sección se enciende con aprobación del consejo.
- [x] Tiendas cercanas que pagan por aparecer: registro y verificación por el SUPER_ADMIN, planes de publicidad versionados con radio y valor, pautas pagadas a la plataforma (no al conjunto), con pago registrado por el SUPER_ADMIN y vencimiento automático.
- [x] Filtro por **cercanía y pago**: una tienda solo aparece en los conjuntos dentro del radio de su plan y mientras su pauta esté activa; el conjunto puede bloquearla con aprobación del consejo.
- [x] Ubicación poco invasiva: entrada «Tiendas cerca» y una tarjeta «Publicidad» que el residente oculta; sin push, correos ni ventanas emergentes, y nada en pagos, portería, asambleas ni las consolas.
- [x] Reportes con pausa automática, categorías administradas por el SUPER_ADMIN y conteos agregados de impresiones y clics por pauta.
- **Migración `0016_comercio_vecinal.sql`:** la ubicación de cada conjunto vive en `ubicaciones_conjunto` (la registra el SUPER_ADMIN en la consola); sin ubicación el conjunto no ve tiendas. La configuración del conjunto está en `configuracion_comercio` y los bloqueos en `tiendas_bloqueadas`, sin motivo: el motivo queda en la solicitud de cambio que aprueba el consejo. La preferencia de ocultar la tarjeta es por usuario (`preferencias_publicidad`).
- **Sección `COMERCIO` de la configuración:** `comercio.emprendimientos_habilitados` (apagada por defecto), `comercio.reportes_para_pausar` (1 a 20), `comercio.tiendas_habilitadas` (encendida por defecto; Fase 20) y `comercio.tiendas_bloqueadas` (lista de identificadores). La pestaña «Comercio vecinal» edita los tres primeros y marca las tiendas cercanas que se bloquean.
- **Visibilidad:** `GET /comercio/disponibilidad` dice si el conjunto tiene emprendimientos encendidos y tiendas cerca. El menú y las rutas `/comercio/tiendas` y `/comercio/emprendimientos` (guard `comercioGuard`) dependen de esa respuesta; si falla, no se muestra nada. La tarjeta «Publicidad» va solo al final del inicio del residente.
- **Orden de la tarjeta:** hasta tres tiendas en un orden que cambia cada día (`md5` del identificador con la fecha), para no favorecer siempre a la misma.
- **Consola del SUPER_ADMIN (`/plataforma/comercio`):** tiendas (registro, verificación, suspensión, pautas, pago, anulación y estadísticas de los últimos 6 meses), planes, categorías, ubicación de conjuntos y reportes.
- **Pruebas:**
  - Unitarias: `frontend/src/app/features/comercio/etiquetas-comercio.spec.ts` (enlaces de contacto, distancia, coordenadas y lista de bloqueos).
  - API: `backend/tests/api/test_comercio.py` (cercanía y pago, bloqueo, pausa por reportes, planes y pautas, emprendimientos sin aprobar o de otro conjunto y unidad oculta).
  - E2E: `frontend/e2e/comercio.spec.ts` (la tarjeta se oculta y no aparece en pagos; sin comercio el menú y la ruta no existen; contacto y reporte de una tienda; publicación y aprobación de un emprendimiento) y la fila de «Tiendas cerca», emprendimientos y la consola en `alineacion.spec.ts`.
- **Revisión del módulo (migración `0029_revision_domicilios.sql`, compartida con la Fase 18):**
  - **«Vive en la unidad»:** un emprendimiento del conjunto exige que el autor habite la unidad (`ContextoConjunto.habita`; `422 UNIDAD_INVALIDA`). El propietario que no reside puede postular uno del vecindario. `MembresiaSalida` agrega `resideEnUnidad` y el formulario solo ofrece las unidades habitadas (sin ninguna, solo «Del vecindario»).
  - **Salida del autor:** al terminar o desactivar una membresía (`dar_de_baja_residente`, también desde el cierre automático de arriendos) se retiran los emprendimientos pendientes, publicados o pausados del autor en ese conjunto: los del conjunto si ya no vive en su unidad, los del vecindario si ya no tiene ninguna residencia vigente en el conjunto. Cada retiro queda en la auditoría (`EMPRENDIMIENTO_RETIRADO_POR_SALIDA`). Si la membresía se reactiva, el emprendimiento no se vuelve a publicar solo.
  - **Retención:** la tarea `emprendimientosAnonimizados` borra los canales de contacto (WhatsApp, teléfono, sitio web) y las fotos (registro en `archivos` y objeto en el almacén) de los emprendimientos rechazados o retirados hace más de los días que fija cada conjunto (`configuracion_retencion.dias_emprendimientos_cerrados`, 90 por defecto; ver «Retenciones configurables (migración 0036)»). Se conservan el nombre, la categoría, el estado y el motivo. Cada conjunto va en su propio punto de guardado; si el almacén falla, el conjunto se revierte y se reintenta en la siguiente ronda. Nueva columna `emprendimientos.anonimizado_en`; la restricción de contacto obligatorio no aplica a los anonimizados.
  - **Fotos:** se cuentan antes de leerlas (`422 DEMASIADAS_FOTOS`, máximo `MAX_FOTOS_EMPRENDIMIENTO` = 5) y se guardan re-codificadas con Pillow (puerto `LimpiadorImagenes`, adaptador `app/infrastructure/imagenes.py`): sin EXIF (ubicación GPS, teléfono, fecha), XMP, comentarios ni chunks de texto de PNG, con la orientación ya aplicada. Una imagen que no se puede decodificar responde `422 IMAGEN_INVALIDA`.
  - **Pruebas:** `backend/tests/api/test_revision_comercio.py`, `backend/tests/unit/test_imagenes.py` y el caso del propietario no residente en `frontend/e2e/comercio.spec.ts`.

### Fase 18 — Integración abierta de domicilios

- [x] Puerto `ProveedorDomicilios` con el adaptador del contrato estándar, alta de proveedores por el SUPER_ADMIN (secreto en Secrets Manager) y aceptación por conjunto con aprobación del consejo.
- [x] Vinculación del residente con código de un solo uso e identificador opaco, consentimiento y desvinculación.
- [x] Eventos entrantes firmados e idempotentes (`pedido.en_camino`, `pedido.cancelado`) que crean el domicilio esperado y avisan al residente.
- [x] Portería: domicilio esperado validado con cédula física y registrado en 3 clics o menos; eventos salientes `domicilio.ingreso` y `domicilio.salida` con reintentos.
- [x] «Espero un domicilio» manual, para cualquier app.
- **Migración `0017_domicilios.sql`:** apps, vinculaciones, domicilios esperados y bitácora de eventos. De cada app solo queda la referencia del secreto en Secrets Manager y sus últimos caracteres como pista.
- **Sección `DOMICILIOS` de la configuración:** `domicilios.apps_aceptadas` (lista de identificadores) y `domicilios.margen_minutos` (0 a 240). La pestaña «Domicilios» marca las apps aceptadas y, en operación, envía el cambio al consejo.
- **Residente (`/domicilios`, «Mis domicilios»):** «Espero un domicilio» con app y comercio opcionales y una franja de máximo 12 horas, los domicilios en curso con su cancelación, y las apps aceptadas con vincular (consentimiento y código de un solo uso) y desvincular.
- **Portería:** la lista «Domicilios esperados» va antes de las personas adentro. «Ingreso» abre el diálogo: si lo anunció la app, el guarda compara la cédula física con el documento anunciado y confirma (3 clics); si lo avisó el residente, escribe nombre, documento y placa.
- **Consola del SUPER_ADMIN (`/plataforma/domicilios`):** registro y edición de apps (URL de eventos https), suspensión y activación, secreto nuevo (se muestra una sola vez) y bitácora de eventos con filtro por app.
- **Pruebas:**
  - API: `backend/tests/api/test_domicilios.py` (firma inválida, marca de tiempo vencida y evento repetido sin efectos; la app nunca recibe datos de la unidad; desvincular invalida el identificador; una app no aceptada no crea domicilios; «Espero un domicilio»; avisos salientes con reintentos).
  - E2E: `frontend/e2e/domicilios.spec.ts` (domicilio anunciado registrado en 3 clics o menos desde portería; aviso manual con datos del domiciliario; «Espero un domicilio» y vinculación del residente; alta de una app con el secreto visible una sola vez) y las filas de las tres pantallas en `alineacion.spec.ts`.
- **Revisión del módulo (migración `0029_revision_domicilios.sql`):**
  - **Franja:** la portería solo ve los domicilios cuya franja ya empezó; el residente ve también los que marcó por adelantado (para cancelarlos). Registrar la entrada antes de la franja responde `409 DOMICILIO_FUERA_DE_FRANJA`. La lista muestra la fecha y la franja completa.
  - **Domicilios adentro:** un domicilio que entró y no tiene salida registrada deja la lista a las `HORAS_MAXIMAS_ADENTRO` (24) horas de la entrada, y la tarea `domiciliosVencidos` lo cierra como `SALIDA` **sin aviso a la app** (la salida real no se conoce; no hace falta otro estado en la base). El registro de acceso sigue abierto en portería. La anonimización por retención también cubre los que siguen en `INGRESO`.
  - **Apps suspendidas:** el worker no toma avisos de una app suspendida; antes de cada toma los cierra como `FALLIDO` con el motivo `APP_SUSPENDIDA`, así que al reactivarla no recibe avisos viejos.
  - **Desvincular:** cancela los domicilios esperados que la app anunció con esa vinculación, cierra como `FALLIDO` (`VINCULACION_REVOCADA`) los avisos que estaban por enviarse para ese identificador y no encola avisos nuevos (por ejemplo, la salida de un domicilio que ya estaba adentro).
  - **Contrato (eventos en desorden):** `pedido.cancelado` de un pedido aún no anunciado se procesa y se guarda en `pedidos_domicilios_cancelados` (por app y referencia); el `pedido.en_camino` posterior se rechaza con `PEDIDO_CANCELADO`. Reenviar `pedido.en_camino` mientras el domicilio sigue esperado actualiza domiciliario, documento, placa, comercio, llegada y vigencia (respuesta `PROCESADO`, sin un segundo aviso al residente); después responde `PEDIDO_REPETIDO`.
  - **Webhook:** el cuerpo se lee por partes y se corta en 64 KB (`413 CUERPO_DEMASIADO_GRANDE`, también si el `Content-Length` lo anuncia). La firma y la marca de tiempo se revisan (`ProveedorDomicilios.verificar_encabezados`) antes de consultar la base y Secrets Manager. El secreto de firma se guarda en memoria `SEGUNDOS_CACHE_SECRETO` (60) segundos por referencia; rotarlo crea una referencia nueva e invalida la anterior.
  - **Purga y auditoría:** la tarea `eventosDomiciliosPurgados` borra, app por app y cada una en su punto de guardado, los eventos `PROCESADO`, `RECHAZADO`, `ENVIADO` y `FALLIDO` con más de los días que fija la plataforma (`retencion_plataforma.dias_eventos_domicilios`, 90 por defecto) y las marcas de pedidos cancelados de la misma antigüedad. La cancelación del residente queda en la auditoría (`DOMICILIO_CANCELADO`). El contrato no tiene un aviso de cancelación hacia la app (solo `domicilio.ingreso` y `domicilio.salida`): no se le avisa; agregarlo exige versionar el contrato con las apps (pendiente).
  - **«Vive en la unidad»:** «Mis domicilios» solo ofrece las unidades que la persona habita (`resideEnUnidad`), igual que el backend.
  - **Pruebas:** `backend/tests/api/test_revision_domicilios.py` (franja, app suspendida, domicilio adentro y anonimización, desvincular, cancelado antes que en camino, reenvío que actualiza, webhook sin secreto con encabezados inválidos y con caché, cuerpos grandes, purga, cancelación auditada y caché del secreto).

### Fase 19 — Restricción de zonas comunes como sanción de convivencia

Complementa el proceso de sanciones de la Fase 6 con la sanción del Art. 59 num. 3 de la Ley 675: la restricción del uso de bienes comunes no esenciales (salón social, BBQ, zonas de recreación).

- [x] Cada conducta sancionable define los días de restricción (0 a 365; 0 = sin restricción) en la pestaña «Convivencia» de la configuración, con aprobación del consejo como los demás parámetros.
- [x] Cada zona común puede marcarse como **esencial**: no se restringe por sanción ni se bloquea por mora (la base de datos impide combinar ambas).
- [x] La decisión copia los días al proceso y lo deja escrito; la restricción corre desde el día de la firmeza (por vencimiento del plazo o por recurso confirmado) y nunca si el recurso revoca la sanción.
- [x] Durante la restricción, el servidor rechaza las reservas de zonas no esenciales de la unidad para cualquier día del periodo (`UNIDAD_RESTRINGIDA`); las zonas esenciales y las demás unidades no se afectan.
- [x] Las reservas que la unidad ya tenía en el periodo no se cancelan solas: la administración recibe un aviso con cuántas son.
- [x] La unidad ve su restricción en «Zonas comunes» y en el expediente; la administración y el consejo ven todas las vigentes. La decisión en PDF incluye la restricción.
- **Migración `0018_restriccion_zonas.sql`:** `zonas_comunes.esencial`, `conductas_sancionables.dias_restriccion` y, en `procesos_sancion`, `dias_restriccion`, `restriccion_desde` y `restriccion_hasta` (ambos inclusive). Las restricciones de la base exigen que el periodo solo exista con la sanción en firme y que dure exactamente los días decididos.
- **API:** `GET /convivencia/restricciones` (vigentes o por empezar; el residente solo ve las de sus unidades). `ProcesoSalida` agrega `diasRestriccion`, `restriccionDesde` y `restriccionHasta`; `ConductaSalida`, `diasRestriccion`; `ZonaComunSalida`, `esencial`.
- **Alineación:** la regla global que centra botones y casillas con la caja de los campos ahora cubre también las filas en cuadrícula (`.grid`), y `alineacion.spec.ts` las revisa.
- **Pruebas:**
  - API: `backend/tests/api/test_restriccion_zonas.py` (validaciones de la configuración; sin firmeza no hay restricción; el periodo corre desde la firmeza; zona esencial, otra unidad y el día siguiente al fin quedan libres; aviso a la administración por reservas previas; visibilidad por rol; recurso confirmado aplica la restricción y revocado no).
  - E2E: `frontend/e2e/restriccion-zonas.spec.ts` (días de restricción de una conducta y zona esencial sin bloqueo por mora), casos nuevos en `convivencia.spec.ts` y `reservas.spec.ts`, y las tres pantallas en `alineacion.spec.ts`.

### Fase 20 — Publicidad de tiendas cercanas apagable por conjunto

- [x] El conjunto decide si muestra la publicidad de tiendas cercanas (`comercio.tiendas_habilitadas`), con aprobación del consejo. Resuelve el pendiente de la sección 11 sobre apagar por completo la publicidad.
- **Migración `0019_publicidad_tiendas.sql`:** columna `tiendas_habilitadas` en `configuracion_comercio`, encendida por defecto para no cambiar a los conjuntos actuales.
- **Comportamiento:** apagada, `GET /comercio/disponibilidad` responde `tiendas: false` (sin entrada en el menú), la lista y la tarjeta salen vacías, el clic de contacto responde 404 y no se suman impresiones ni clics. Los casos de uso revisan el interruptor y la consulta de tiendas visibles lo repite como respaldo. Los bloqueos individuales se conservan para cuando se vuelva a encender.
- **Pruebas:**
  - API: `backend/tests/api/test_comercio.py` (apagada no hay tiendas, tarjeta ni clics y las estadísticas no cambian; al encenderla vuelven a aparecer).
  - E2E: `frontend/e2e/comercio.spec.ts` (la administración apaga la publicidad y el cambio va al consejo).

### Fase 21 — Página pública del conjunto (ficha, fotos y empleos)

- [x] Ficha, fotos y vacantes editables por la administración y publicadas en `/c/<dirección-web>` (sección 6.28).
- **Migración `0038_vitrina.sql`:** `vitrinas` (una por conjunto, dirección web única), `vitrina_fotos` (referencia a `archivos` del mismo conjunto) y `vacantes`, con las validaciones en la base además de en el dominio.
- **API:**
  - Portal: `GET/PUT /vitrina`, `POST /vitrina/fotos`, `PUT /vitrina/fotos/orden`, `GET/DELETE /vitrina/fotos/{id}`, `POST /vitrina/vacantes`, `PUT /vitrina/vacantes/{id}` y `POST /vitrina/vacantes/{id}/cierre`.
  - Pública: `GET /publico/conjuntos/{direccion}` y `GET /publico/conjuntos/{direccion}/fotos/{id}`. Las fotos salen del mismo origen porque la página de venta solo admite imágenes propias (`img-src 'self'`).
- **Infraestructura:** `escribir-config.sh` toma `UrlLanding` del stack `landing` y escribe `paginaPublicaUrl` en la configuración del portal para mostrar el enlace completo.
- **Pruebas:**
  - API: `backend/tests/api/test_vitrina.py` (borrador y 404 sin publicar, publicación y vista pública sin campos internos, requisitos para publicar, dirección única, roles, límite y orden de fotos, aislamiento entre conjuntos y vacantes).
  - E2E: `frontend/e2e/vitrina.spec.ts` (publicar, dirección ocupada, consejo en lectura, vacante publicada y cerrada, el residente no la ve), `frontend/e2e/landing/conjunto.spec.ts` (página publicada, sin dirección, inexistente y alineación a 1280 y 375 px) y las tres pestañas en `alineacion.spec.ts`.

### Fase 22 — Registro de proveedores y licitaciones

- [x] Registro público de proveedores con revisión de la administración, licitaciones con propuestas selladas, justificación votada por el consejo y resultados en la página pública (sección 6.29).
- **Migración `0039_licitaciones.sql`:** `registros_proveedor`, `licitaciones`, `invitaciones_licitacion` (token guardado como hash), `propuestas_licitacion` (una por invitación) y `votos_licitacion` (por ronda), más `licitacion_min_propuestas` y `umbral_licitacion` en `configuracion_egresos`.
- **API:**
  - Portal: `GET /proveedores/registros`, `POST /proveedores/registros/{id}/aprobacion` y `/rechazo`, `GET /proveedores/registros/{id}/rut` y `/camara`; `GET/POST /licitaciones`, `GET/PUT /licitaciones/{id}`, `POST /licitaciones/{id}/apertura`, `/ampliacion`, `/invitaciones`, `/termino`, `/adjudicacion` y `/votos`, y `GET /licitaciones/{id}/propuestas/{pid}/documento` (`409 PROPUESTAS_SELLADAS` antes del cierre).
  - Pública: `POST /publico/conjuntos/{direccion}/proveedores` y `GET/POST /publico/licitaciones/{token}`. `GET /publico/conjuntos/{direccion}` agrega `licitaciones`.
- **Infraestructura:** la distribución de la página de venta reenvía todos los métodos de `/api/v1/publico/*` (el registro es un POST) y su WAF reemplaza el límite de 8 KB del cuerpo por una regla que solo exime el multipart, como la del portal.
- **Pruebas:**
  - API: `backend/tests/api/test_licitaciones.py` (registro y revisión, cupo de pendientes, licitación sellada adjudicada y publicada, justificación votada por el consejo desde el umbral, bajo el umbral sin justificar y desierta, reglas de la licitación, y configuración con aprobación del consejo).
  - E2E: `frontend/e2e/licitaciones.spec.ts` (crear y abrir, invitar con propuestas selladas, motivo y justificación, adjudicación directa, voto del consejo, registros, auditoría en lectura, residente sin menú y la página del proveedor), `frontend/e2e/landing/registro-proveedor.spec.ts` (registro, error de la API y alineación a 1280 y 375 px), las licitaciones en `landing/conjunto.spec.ts` y el listado, detalle y propuesta en `alineacion.spec.ts`.

### Fase 23 — Unidades en arriendo y en venta

- [x] El propietario anuncia su unidad, la administración la aprueba o la rechaza con motivo y la página pública muestra los anuncios vigentes sin la unidad exacta (sección 6.30).
- **Migración `0040_anuncios.sql`:** `anuncios_unidad` (un vigente por unidad y tipo, con índice único parcial) y `anuncio_fotos`.
- **API:**
  - Portal: `GET /anuncios/mios`, `POST /anuncios`, `PUT /anuncios/{id}`, `POST /anuncios/{id}/fotos`, `GET/DELETE /anuncios/{id}/fotos/{fotoId}`, `POST /anuncios/{id}/renovacion` y `/retiro`; para la revisión, `GET /anuncios` y `POST /anuncios/{id}/aprobacion` y `/rechazo`.
  - Pública: `GET /publico/conjuntos/{direccion}` agrega `anuncios`, y `GET /publico/conjuntos/{direccion}/anuncios/{id}/fotos/{fotoId}` sirve las fotos de los anuncios publicados.
- **Pruebas:**
  - API: `backend/tests/api/test_anuncios.py` (solo el propietario publica y queda por revisar, validaciones, revisión con publicación, renovación y vencimiento, rechazo y corrección, retiro por el autor y por la administración, deja de verse si el autor deja de ser propietario, y cupo de fotos).
  - E2E: `frontend/e2e/anuncios.spec.ts` (publicar, corregir y retirar, quien no es propietario no ve la opción, aprobar y rechazar, y consejo en lectura), los anuncios en `landing/conjunto.spec.ts` y el propietario y la revisión en `alineacion.spec.ts`.


### Fase 24 — Reservas para externos

- [x] Personas externas reservan zonas comunes y celdas de visitantes desde la página pública, la administración aprueba y el externo paga con Wompi o Bre-B (sección 6.31).
- **Migración `0041_reservas_externas.sql`:** `reservas_externas` (enlace guardado como hash) y `pagos_reserva_externa`, más `externos` y `valor_externos` en las zonas, `reservable_externos` en las celdas, `valor_dia_externo` y `max_dias_externo` en `configuracion_parqueaderos` y `horas_pago_externo` en la configuración de zonas.
- **API:**
  - Portal: `GET /reservas-externas`, `GET /reservas-externas/hoy`, `POST /reservas-externas/{id}/aprobacion`, `/rechazo` y `/cancelacion`, y `POST /reservas-externas/pagos/{pagoId}/revision`.
  - Pública: `GET/POST /publico/conjuntos/{direccion}/reservas-externas`, `GET /publico/conjuntos/{direccion}/reservas-externas/ocupacion`, `GET /publico/reservas-externas/{token}` y `POST /publico/reservas-externas/{token}/wompi`, `/verificacion`, `/transferencia` y `/cancelacion`.
- **Tareas:** `pagosReservasExternasConciliados` y `reservasExternasVencidas`.
- **Pruebas:**
  - API: `backend/tests/api/test_reservas_externas.py` (oferta solo con página publicada y medio de pago, zona aprobada, pagada con Wompi y cancelada, celda con Bre-B y portería, visitante que sale antes de la reserva, cruces, límites y validaciones, cancelación del externo, vencimiento y pago tardío, y rechazo y anonimización).
  - E2E: `frontend/e2e/reservas-externas.spec.ts` (aprobar, rechazar y revisar transferencias, portería solo del día, transferencia del externo, pago con Wompi y cancelación, y enlace inválido), `frontend/e2e/landing/reserva-externa.spec.ts` (solicitud de zona y de celda, y sin oferta), la zona esencial en `restriccion-zonas.spec.ts` y el panel, la página del externo y la solicitud en `alineacion.spec.ts`.
---

## 9. Criterios de aceptación (Definition of Done)

- [x] Un usuario `RESIDENT` de la Torre 1 Apto 101 **no puede** ver ni consultar por API datos de la Torre 1 Apto 102 ni de otro conjunto.
- [x] El cálculo masivo de cuentas de cobro distribuye el presupuesto **exactamente** según el coeficiente de cada unidad, sin errores de redondeo (la suma de las cuotas es igual al presupuesto).
- [x] Una unidad con cartera vencida es bloqueada automáticamente al intentar reservar una zona con `bloquear_si_en_mora = true`.
- [x] Un guarda registra la llegada de un domicilio en **3 clics o menos** desde la pantalla principal de portería.
- [x] Un visitante sin celular puede ingresar con su cédula si tiene una autorización vigente, y un QR o código corto ya usado o fuera de horario es rechazado.
- [x] Los datos de visitantes se anonimizan al cumplirse el plazo de retención del conjunto.
- [x] El mapa de parqueaderos de portería refleja una asignación o liberación en menos de 3 segundos, sin recargar la página.
- [x] Una celda con aviso "Voy llegando" vigente no se puede asignar a un visitante, y si estaba prestada, portería recibe la alerta y el residente la confirmación al liberarse.
- [x] Un visitante nunca recibe una celda privada que su residente no haya ofrecido (modalidad PRIVADO).
- [x] El sorteo de parqueaderos comunales se puede reproducir con su semilla y da el mismo resultado.
- [x] El cobro de parqueadero respeta los minutos gratis, el modo de inicio del cobro, la unidad de cobro y el tope diario configurados por el conjunto (pruebas unitarias con casos límite).
- [x] Un pago Nequi aprobado en Wompi marca el cobro como pagado en la tablet en segundos, y un evento de Wompi repetido no duplica el pago.
- [x] No se puede cerrar la salida de un visitante con saldo pendiente sin pago, cargo a la unidad o exoneración con motivo.
- [x] El cierre de turno de caja muestra el efectivo esperado y registra cualquier diferencia.
- [x] Un pago de cuota por Wompi aprobado se imputa automáticamente y genera el recibo PDF sin intervención del admin.
- [x] El ADMIN no puede cambiar las llaves de Wompi, la llave Bre-B ni los canales de recaudo sin la aprobación del consejo; mientras tanto sigue vigente la configuración anterior.
- [x] Ningún parámetro de configuración cambia sin la aprobación de **todos** los consejeros activos; un solo rechazo rechaza la solicitud completa, y el ADMIN no puede crear ni asignar el rol CONSEJO.
- [x] Al aprobarse una solicitud, todos sus cambios se aplican juntos o ninguno, y el historial muestra el antes y el después de cada parámetro.
- [x] Un conjunto no pasa a operación sin consejo registrado con acta y sin la aprobación unánime de su configuración inicial.
- [x] Un AUDITOR puede consultar toda la información financiera pero no modificar nada, y cada consulta de datos de una unidad queda registrada.
- [x] Solo propietarios activos pueden tener rol CONSEJO o AUDITOR. El rol AUDITOR solo lo asigna el sorteo, nadie puede asignarlo a mano, y vence solo al terminar el turno.
- [x] El módulo de IA solo procesa datos de conjuntos habilitados por el SUPER_ADMIN, respeta el límite mensual de costo, envía los datos seudonimizados y el ADMIN no puede ver señales que no se hayan convertido en hallazgo.
- [x] El sorteo de auditores no repite a nadie hasta que todos los inscritos elegibles hayan tenido turno, y se puede reproducir con su semilla.
- [x] El informe mensual de transparencia se genera y envía automáticamente a los propietarios, y no contiene nombres ni unidades identificables.
- [x] Un arrendatario no ve deudas anteriores al inicio de su arriendo y pierde el acceso al terminar el arriendo.
- [x] Un propietario no residente no puede autorizar visitas ni usar el parqueadero de la unidad que no ocupa.
- [x] Un pago por llave Bre-B se concilia con su movimiento del extracto bancario importado.
- [x] La factura de suscripción aplica correctamente tarifa base, condiciones negociadas vigentes, mínimo y descuento anual, y muestra el detalle en el PDF.
- [x] Aprobar un pago actualiza `saldo_pendiente`, el estado de la cuenta y `estado_cartera` en una sola transacción.
- [x] Ningún usuario accede a datos sin haber aceptado la política de Habeas Data.
- [x] El backend rechaza (401) tokens vencidos, con firma inválida, de otro User Pool o de otro app client, e ID tokens usados como access token.
- [x] Un usuario desactivado pierde el acceso de inmediato aunque su token aún no haya vencido.
- [x] Login, primer ingreso, MFA, recuperación y cambio de contraseña funcionan de punta a punta **solo con pantallas de tuCasa**: ningún flujo muestra pantallas ni correos con la apariencia por defecto de AWS.
- [x] La recuperación de contraseña no revela si un correo está registrado.
- [x] Al generar la facturación del mes, cada propietario y arrendatario recibe por correo el PDF de su cuenta de cobro, y el ADMIN ve el estado de entrega de cada envío.
- [x] Un PDF generado nunca se sobrescribe y su hash coincide con el archivo guardado.
- [x] Cambiar la tasa de mora de un conjunto no altera los intereses de meses anteriores.
- [x] Ninguna liquidación de intereses supera 1,5 veces el interés bancario corriente vigente en el mes, aunque la tasa configurada sea mayor.
- [x] La configuración no acepta un fondo de imprevistos menor al 1 % del presupuesto, y su saldo cuadra con la suma de sus movimientos.
- [x] Un paz y salvo no se emite si la unidad tiene saldo pendiente; su código de verificación muestra si está vigente o anulado sin revelar montos.
- [x] Un pago con referencia de unidad en un archivo de recaudo se concilia e imputa sin intervención del ADMIN.
- [x] Un egreso no se puede marcar como pagado sin la aprobación del consejo (o como urgente con motivo y dentro del tope); uno mayor al umbral necesita el voto favorable de todos los consejeros, y dos egresos al mismo proveedor en 30 días se suman para aplicar el umbral.
- [x] Una multa solo llega a la cuenta de cobro si su proceso de sanción está en firme.
- [x] Una unidad en mora puede solicitar y realizar su trasteo.
- [x] Un cobro gravado no se puede activar sin el concepto tributario adjunto, y con facturación activa cada cobro pagado tiene su factura electrónica aceptada o un error visible.
- [x] Un residente sin push activo recibe por correo los avisos inmediatos.
- [x] Con la suscripción `SUSPENDIDA`, la administración queda en solo lectura pero portería y residentes siguen operando.
- [x] El frontend compila sin errores (`ng build`, TypeScript strict) y el backend pasa `ruff`, `mypy` y `pytest`.
- [x] El código no contiene datos de prueba, simulados ni quemados: la configuración viene de variables de entorno o Secrets Manager, el frontend la lee en tiempo de ejecución, y los datos solo entran por la aplicación o por los comandos de operación.

### Matriz de verificación

Cada criterio tiene al menos una prueba automática que corre en CI. Las rutas son relativas a la raíz del repositorio.

| # | Criterio | Prueba |
|---|---|---|
| 1 | Aislamiento entre unidades y conjuntos | `backend/tests/api/test_aislamiento.py::test_residente_no_accede_a_otra_unidad_ni_a_otro_conjunto`, `::test_la_base_impide_ligar_una_unidad_de_otro_conjunto` |
| 2 | Reparto exacto por coeficiente | `backend/tests/unit/test_cartera.py::test_mayor_residuo_suma_exactamente_el_presupuesto`, `::test_mayor_residuo_suma_exacta_con_coeficientes_aleatorios` |
| 3 | Reserva bloqueada por mora | `backend/tests/api/test_comunidad.py::test_reserva_bloqueada_por_mora`; `frontend/e2e/reservas.spec.ts` |
| 4 | Domicilio en 3 clics | `frontend/e2e/porteria-domicilio.spec.ts` (cuenta los clics reales) |
| 5 | Ingreso por cédula; QR o código usado o fuera de horario | `backend/tests/api/test_visitas.py::test_codigo_corto_y_documento_y_limite_de_intentos`, `::test_visita_previa_por_qr_exige_cedula_y_se_usa_una_sola_vez`, `::test_codigo_corto_ya_usado_es_rechazado`, `::test_qr_o_codigo_fuera_de_horario_es_rechazado` |
| 6 | Anonimización de visitantes | `backend/tests/api/test_visitas.py::test_vencimiento_y_anonimizacion` |
| 7 | Mapa en tiempo real (< 3 s) | `frontend/e2e/mapa-tiempo-real.spec.ts`; `backend/tests/api/test_parqueaderos.py::test_eventos_en_tiempo_real` |
| 8 | "Voy llegando" y celda prestada | `backend/tests/api/test_parqueaderos.py::test_mi_parqueadero_voy_llegando_y_prestamo` |
| 9 | Celda privada no ofrecida | `backend/tests/api/test_parqueaderos.py::test_visitante_nunca_recibe_celda_privada_no_ofrecida` |
| 10 | Sorteo de parqueaderos reproducible | `backend/tests/unit/test_parqueaderos.py::test_sorteo_reproducible_e_independiente_del_orden`; `backend/tests/api/test_parqueaderos.py::test_sorteo_reproducible` |
| 11 | Reglas de cobro de parqueadero | `backend/tests/unit/test_parqueaderos.py` (minutos gratis, modo de inicio, unidad de cobro y tope diario con casos límite) |
| 12 | Nequi por Wompi sin duplicados y aviso a la tablet | `backend/tests/api/test_parqueaderos.py::test_nequi_con_webhook_firmado` |
| 13 | Salida con saldo pendiente | `backend/tests/api/test_parqueaderos.py::test_visitante_paga_en_efectivo_y_cierra_caja`, `::test_dentro_del_tiempo_gratis_sale_sin_cobro_y_exoneracion`, `::test_cargo_a_unidad_y_llave_bre_b` |
| 14 | Cierre de turno de caja | `backend/tests/api/test_parqueaderos.py::test_visitante_paga_en_efectivo_y_cierra_caja` |
| 15 | Pago de cuota por Wompi imputado con recibo | `backend/tests/api/test_cartera.py::test_pago_wompi_por_webhook` |
| 16 | Canales de recaudo sujetos al consejo | `backend/tests/api/test_configuracion_parqueaderos.py::test_en_operacion_recaudo_espera_al_consejo`, `::test_en_operacion_llave_breb_y_canales_esperan_al_consejo` |
| 17 | Unanimidad del consejo; el ADMIN no asigna CONSEJO | `backend/tests/api/test_configuracion.py::test_en_operacion_un_rechazo_rechaza_la_solicitud`; `backend/tests/api/test_usuarios_conjunto.py::test_admin_no_crea_ni_asigna_el_rol_consejo`, `::test_ningun_endpoint_recibe_el_rol_de_una_membresia` |
| 18 | Aplicación atómica e historial | `backend/tests/api/test_configuracion.py::test_solicitud_se_aplica_completa_o_no_se_aplica`, `::test_historial_muestra_antes_y_despues_de_cada_parametro` |
| 19 | Paso a operación con consejo y acta | `backend/tests/api/test_configuracion.py::test_paso_a_operacion_requiere_consejo_y_coeficientes_completos`; `backend/tests/api/test_organos.py::test_consejero_sin_acta_se_rechaza` |
| 20 | AUDITOR en solo lectura y consultas registradas | `backend/tests/api/test_transparencia.py::test_auditor_consulta_todo_lo_financiero_pero_no_modifica_nada` |
| 21 | CONSEJO y AUDITOR solo propietarios; AUDITOR por sorteo | `backend/tests/api/test_transparencia.py::test_rol_auditor_solo_por_sorteo_y_vence_al_terminar_el_turno`; `backend/tests/api/test_organos.py`; `backend/tests/api/test_usuarios_conjunto.py::test_ningun_endpoint_recibe_el_rol_de_una_membresia` |
| 22 | Revisión de fraude con IA | `backend/tests/api/test_fraude.py`; `backend/tests/unit/test_fraude.py` |
| 23 | Rotación del sorteo de auditores | `backend/tests/unit/test_rotacion_auditores.py`; `backend/tests/api/test_transparencia.py::test_sorteo_rota_sin_repetir_y_se_reproduce_con_la_semilla` |
| 24 | Informe mensual automático y anónimo | `backend/tests/api/test_informes.py::test_tarea_mensual_publica_y_envia_el_informe_sin_datos_identificables` |
| 25 | Arrendatario: deudas y acceso | `backend/tests/api/test_cartera.py::test_arrendatario_no_ve_deudas_anteriores_a_su_arriendo`; `backend/tests/api/test_residentes.py::test_tarea_periodica_cierra_arriendos_vencidos` |
| 26 | Propietario no residente | `backend/tests/api/test_visitas.py::test_propietario_no_residente_no_autoriza_visitas`; `backend/tests/api/test_parqueaderos.py::test_mi_parqueadero_voy_llegando_y_prestamo` (ayudante `_propietario_ausente_no_usa_la_celda`); `backend/tests/api/test_porteria.py` (trasteos) |
| 27 | Conciliación Bre-B con el extracto | `backend/tests/api/test_cartera.py::test_extracto_sugiere_movimiento_para_pago_bre_b`; `backend/tests/api/test_parqueaderos.py::test_cargo_a_unidad_y_llave_bre_b`; `frontend/e2e/cartera-parqueadero.spec.ts` |
| 28 | Factura de suscripción y su PDF | `backend/tests/unit/test_suscripciones.py`; `backend/tests/api/test_suscripciones.py::test_pdf_de_la_factura_muestra_el_detalle_del_calculo` |
| 29 | Aprobación de pago: saldo, estado y cartera | `backend/tests/api/test_cartera.py::test_facturacion_aprobacion_recibo_y_pdf`, `::test_mora_e_imputacion_a_intereses` (ayudante `_pago_total_deja_al_dia`) |
| 30 | Habeas Data | `backend/tests/api/test_habeas_data.py` |
| 31 | Validación de tokens | `backend/tests/unit/test_verificador.py`; `backend/tests/api/test_autenticacion.py` |
| 32 | Usuario desactivado | `backend/tests/api/test_autenticacion.py::test_usuario_desactivado_pierde_acceso_de_inmediato` |
| 33 | Identidad solo con pantallas de tuCasa | `frontend/e2e/identidad.spec.ts`; `backend/tests/unit/test_custom_message.py` |
| 34 | Recuperación sin revelar correos | `frontend/e2e/recuperacion-privada.spec.ts` |
| 35 | PDF por correo y estado de entrega | `backend/tests/api/test_cartera.py::test_cuenta_de_cobro_llega_a_propietario_y_arrendatario_con_estado_de_entrega` |
| 36 | PDF inmutable con hash | `backend/tests/api/test_cartera.py::test_certificados_verificacion_publica_y_anulacion` (ayudante `_verificar_pdfs_inmutables`) |
| 37 | Cambio de tasa de mora | `backend/tests/api/test_cartera.py::test_cambiar_la_tasa_de_mora_no_altera_meses_anteriores` |
| 38 | Tope de 1,5 veces el bancario corriente | `backend/tests/unit/test_cartera.py::test_tope_mensual_es_uno_y_medio_del_bancario_corriente_sin_superar_la_usura`, `::test_tasa_aplicable_nunca_supera_el_tope_y_sin_referencia_no_hay_interes` |
| 39 | Fondo de imprevistos | `backend/tests/api/test_cartera.py::test_fondo_minimo_del_uno_por_ciento_y_saldo_cuadrado` |
| 40 | Paz y salvo y verificación pública | `backend/tests/api/test_cartera.py::test_certificados_verificacion_publica_y_anulacion` |
| 41 | Recaudo referenciado automático | `backend/tests/api/test_cartera.py::test_recaudo_referenciado_aprueba_y_no_duplica` |
| 42 | Egresos: aprobación, urgentes y acumulado | `backend/tests/api/test_transparencia.py` (aprobación y acumulado por proveedor), `::test_egreso_sin_aprobacion_no_se_paga_y_el_urgente_exige_motivo` |
| 43 | Multa solo en firme | `backend/tests/api/test_gestion.py::test_proceso_con_votos_del_consejo_firmeza_y_multa`, `::test_multa_sancionada_sin_firmeza_no_llega_a_la_cuenta_de_cobro` |
| 44 | Trasteo con la unidad en mora | `backend/tests/api/test_porteria.py::test_unidad_en_mora_solicita_y_realiza_su_trasteo` |
| 45 | Cobro gravado y factura electrónica | `backend/tests/api/test_contabilidad.py::test_facturacion_exige_concepto_y_registra_ingresos_gravados`, `::test_cada_cobro_gravado_tiene_su_factura_aceptada_o_rechazada_visible` |
| 46 | Avisos por correo sin push | `backend/tests/api/test_visitas.py::test_sin_respuesta_se_sigue_el_protocolo`; `backend/tests/api/test_porteria.py::test_correspondencia_con_foto_y_aviso`; `backend/tests/api/test_parqueaderos.py::test_mi_parqueadero_voy_llegando_y_prestamo` |
| 47 | Suscripción suspendida | `backend/tests/api/test_suscripciones.py::test_facturacion_mora_suspension_y_pago` (ayudante `_residente_sigue_operando`) |
| 48 | Compilación y calidad | CI (`.github/workflows/ci.yml`): `ruff`, `mypy app`, `pytest`, `ng build` estricto, lint, pruebas y E2E del frontend |
| 49 | Sin datos quemados | `backend/tests/unit/test_sin_datos_quemados.py` (recorre el código de producción en cada `pytest`) |

---

## 10. Ajustes al requerimiento original

Al revisar la especificación aparecieron vacíos e inconsistencias. Este README ya incorpora los ajustes:

| # | Hallazgo | Ajuste propuesto |
|---|---|---|
| 1 | Stack original: Next.js + Prisma | **Angular** (frontend) + **FastAPI** (backend), con SQL explícito sin ORM (psycopg), migraciones SQL versionadas y Pydantic, y un cliente TypeScript generado desde OpenAPI en lugar de Zod compartido |
| 2 | Autenticación propia con `password_hash` | **Amazon Cognito** como motor de identidad (contraseñas, recuperación, MFA, protección contra ataques) con **pantallas y correos propios de tuCasa**. `User` pierde `password_hash` y gana `cognito_sub` |
| 3 | `SUPER_ADMIN` no existe en el enum de `Membership.rol`, que siempre exige un conjunto | Grupo `super-admin` de Cognito (rol de plataforma), con MFA obligatorio |
| 4 | `CuentaCobro` no tiene relación con `ConceptoCobro`, aunque puede haber varios conceptos por periodo | Nueva tabla `CuentaCobroItem` |
| 5 | Las reglas hablan de "unidades activas", pero `Unidad` no tiene campo `activa` | Agregar `Unidad.activa` |
| 6 | La imputación descuenta "de la más antigua" sin distinguir interés y capital | Abonar primero a intereses y luego a capital (Art. 1653 C.C.), con trazabilidad en `AplicacionPago` |
| 7 | Un pago puede cubrir varias cuentas o dejar excedente | `AplicacionPago` (N:M) y saldo a favor |
| 8 | La tasa de mora está en `Conjunto` sin historial ni tope | Parametrizable por conjunto con historial de vigencias (`TasaMora`), recordatorio del tope legal (Art. 30 Ley 675) y registro en `AuditLog` |
| 9 | El radicado de PQRS puede colisionar si se generan dos a la vez | Tabla `Consecutivo` con bloqueo de fila |
| 10 | El registro por invitación (`/register-invite/[token]`) no tiene modelo de datos | Se reemplaza por la invitación de Cognito (`AdminCreateUser` + contraseña temporal). No hace falta tabla `Invitacion` ni ruta de registro |
| 11 | El rol en un token seguiría vigente aunque se le retire a alguien | Los roles por conjunto se leen de la base de datos en cada petición, no del token |
| 12 | El webhook de pagos no tiene idempotencia | `Pago.id_externo` único y `proveedor_externo` |
| 13 | No hay trazabilidad de acciones financieras | `AuditLog` |
| 14 | El redondeo de cuotas no está definido | Método del mayor residuo sobre pesos enteros |
| 15 | No hay ruta de documentos para el residente, ni gestión de vehículos y mascotas en las fases | Se agregan rutas y tareas en las fases 2 y 6 |
| 16 | `CuentaCobro` puede duplicarse si el cron corre dos veces | Restricción única `(unidad_id, periodo)` |
| 17 | La especificación pide Habeas Data para "visitantes recurrentes" con login | Los visitantes no tienen cuenta: el residente registra la visita con fecha y franja horaria |
| 18 | Las suscripciones SaaS no tienen modelo de datos | `TarifaSuscripcion`, `Suscripcion`, `FacturaSuscripcion` y `PagoSuscripcion`, con precio por cantidad de viviendas |
| 19 | La cuenta de cobro solo se ve en pantalla | PDF como evidencia, inmutable y con hash, enviado por correo con seguimiento de entrega |
| 20 | La especificación no contempla parqueaderos más allá del tipo de unidad PARQUEADERO | Módulo de parqueaderos con modalidades privado, comunal y mixto, ocupación en tiempo real, asignación temporal a visitantes, préstamo de celdas, aviso "voy llegando" y sorteo |
| 21 | Las notificaciones push quedaban como stub | Web Push real en el MVP, porque los avisos de parqueadero y de visitantes deben llegar al instante |
| 22 | La pasarela de pagos quedaba como stub | Integración real con Wompi en el MVP, una cuenta por conjunto, para cuotas de administración y parqueadero de visitantes |
| 23 | Habilitar una pasarela permite que un administrador desvíe el recaudo | Canal de llave Bre-B directo a la cuenta del conjunto, rol CONSEJO designado por tuCasa con acta, doble aprobación de cambios en canales de recaudo, conciliación con extracto e informe mensual al consejo |
| 24 | Los parámetros del conjunto estaban repartidos en varias pantallas y los cambiaba el admin solo | Ventana única de configuración; todo cambio requiere aprobación unánime del consejo, con historial y versiones |
| 25 | No existía control independiente de la administración y el consejo | Rol de propietario auditor, **rotado mensualmente por sorteo** entre los propietarios inscritos, con acceso de lectura, hallazgos, informe de cierre y registro de consultas |
| 26 | La comunidad no tenía información sobre el manejo de los recursos | Informes de transparencia automáticos (mensual y anual) sin datos personales, y registro de egresos con soporte |
| 27 | Propietarios, arrendatarios y familiares tenían los mismos permisos | Permisos según el tipo de residente, propietario residente o no residente, periodo de arriendo y gestión de ocupantes por el propietario |
| 28 | La detección de fraude dependía solo de la revisión humana | Módulo de revisión con IA (reglas, estadística y modelos Claude en Bedrock), habilitado solo por el SUPER_ADMIN y fuera de los planes, que entrega señales con evidencia al consejo y al auditor |
| 29 | No existían paz y salvo ni certificado de deuda | Emisión desde la app con firma del ADMIN y verificación pública (6.18) |
| 30 | El fondo de imprevistos no se controlaba | Concepto automático con mínimo legal del 1 % y saldo separado (6.2) |
| 31 | La tasa de mora solo mostraba un recordatorio del tope legal | Tope automático con la tasa certificada por la Superintendencia Financiera (6.3) |
| 32 | Conciliación solo manual | Referencia por unidad y lectores de extracto y recaudo bancario (6.4) |
| 33 | No había trasteos, llamadas de portería, sanciones, mantenimientos ni pólizas | Módulos nuevos (6.6, 6.19, 6.20, 6.21) |
| 34 | Riesgo tributario no identificado en cobros de parqueadero y alquiler de zonas comunes | Concepto tributario obligatorio y facturación electrónica de ingresos gravados (6.22) |
| 35 | WhatsApp como canal sin costo definido | Push y correo como canales del MVP; WhatsApp pendiente (6.25, 13.5) |
| 36 | Los egresos solo se registraban, sin aprobación previa | Aprobación del consejo antes de pagar: mayoría hasta $5.000.000 (configurable) y unanimidad por encima, con control de fraccionamiento y urgencias ratificadas |

---

## 11. Decisiones

**Tomadas:**

- Frontend **Angular** + backend **FastAPI**.
- Identidad con **Amazon Cognito (plan Essentials)** y pantallas y correos propios de tuCasa.
- Tokens en `localStorage` con CSP estricta.
- **Angular Material** + Tailwind.
- Toda la infraestructura en **AWS**, declarada con **CloudFormation**.
- Los visitantes **no tienen login**: el residente registra la visita con fecha y franja horaria.
- La **tasa de mora es parametrizable por conjunto**, con historial de vigencias.
- La **suscripción es por conjunto** y su valor depende de la cantidad de viviendas. El costo es parametrizable: tarifa base general con tramos, condiciones negociadas por conjunto y descuento por pago anual.
- **Parqueaderos** con modalidades privado, comunal y mixto, mapa de ocupación en tiempo real, asignación temporal a visitantes y aviso "voy llegando" para liberar la celda del residente.
- **Cobro de parqueadero a visitantes** parametrizable por conjunto (minutos gratis, inicio del cobro, valor por hora), con registro del recaudo, turnos de caja y pago en línea con **Wompi** (Nequi y llaves Bre-B).
- **Pago de cuotas en línea** por Wompi y por **llave Bre-B directa** a la cuenta bancaria del conjunto, con conciliación contra el extracto.
- **Control del consejo:** rol CONSEJO designado por tuCasa con el acta. **Todo cambio de configuración** del conjunto (incluidos canales de recaudo y administradores) requiere la aprobación de **todos** los consejeros.
- **Ventana única de configuración** con todos los parámetros y usuarios del conjunto, borradores, envío a aprobación e historial. La unanimidad aplica a **todos** los parámetros, incluidos los operativos.
- **Propietarios auditores** que se inscriben voluntariamente y **rotan cada mes por sorteo**, sin repetir hasta que todos hayan auditado, con acceso de lectura y hallazgos, e **informes de transparencia** automáticos para los propietarios.
- **Arrendatarios y familiares** con permisos distintos a los de los propietarios.
- **Revisión de fraude con IA** (Claude en Amazon Bedrock), habilitada conjunto por conjunto solo por el SUPER_ADMIN y no incluida en ningún plan. Desde la Fase 16 es un **complemento oculto**: apagado no aparece para ningún rol del conjunto, tiene tope mensual con pausa y bitácora.
- Las **cuentas de cobro** y los **recibos de pago aprobados** se generan en **PDF como evidencia** y se envían por correo a propietarios y arrendatarios de la unidad.
- Portería valida visitas con QR (cámara y lector físico), código corto, cédula o búsqueda por unidad, con aprobación del residente en el momento como respaldo. La cédula física se verifica siempre.
- Entran al MVP: **paz y salvo y certificado de deuda**, **fondo de imprevistos**, **tope automático de la tasa de mora**, **trasteos**, **exportación contable**, **recaudo referenciado**, **sanciones con debido proceso**, **mascotas con vacunas y pólizas**, **revisor fiscal**, **mantenimientos, contratos y pólizas**, **llamada de portería por la app** y **facturación electrónica de ingresos gravados** (sujeta al concepto tributario).
- **Aprobación de egresos por el consejo** antes de pagarse: mayoría hasta el umbral y unanimidad por encima. El umbral es de **$5.000.000 por defecto**, configurable por conjunto con aprobación del consejo.
- Los **arrendatarios nunca ven los informes de transparencia**; no es configurable por conjunto.
- Avisos por **notificaciones push y correo**. tuCasa no asume por ahora el costo de WhatsApp.
- Del visitante se pide nombre, documento y celular opcional; no se pide correo ni se toman fotos. Sus datos se anonimizan a los 12 meses (configurable por conjunto).
- **Comercio vecinal:** los emprendimientos del conjunto y del vecindario no se cobran; las **tiendas cercanas pagan** una pauta a la plataforma (no al conjunto) para aparecer, filtradas por **cercanía y pago**, en lugares poco invasivos y nunca con push ni correos promocionales (sección 6.26).
- **Domicilios:** tuCasa no maneja pedidos ni pagos; ofrece una **integración abierta** para cualquier app de domicilios, centrada en la entrada por portería (sección 6.27).

**Pendientes:**

1. **Lectura de placas (P15)**: pendiente para después del MVP. Las asambleas (P13) quedaron en la Fase 15.
2. **WhatsApp (P7):** definir si se ofrece como complemento pagado por el conjunto (sección 13.5).
3. **Concepto tributario (P5):** obtenerlo antes de lanzar el cobro de parqueadero y el alquiler de zonas comunes, y elegir el proveedor de facturación electrónica.
4. **Comercio vecinal:** definir si se publican en la app de domicilios los emprendimientos que lo autoricen. Apagar por completo la publicidad de tiendas ya es posible por conjunto (Fase 20).

---

## 12. Convenciones de desarrollo

- **Idioma:** dominio y modelos en español (como en la especificación). Código de infraestructura en inglés cuando sea estándar.
- **Nombres:** `snake_case` en Python y base de datos, `camelCase` en TypeScript. Los esquemas Pydantic exponen el JSON en `camelCase` (`alias_generator`) para que el cliente generado sea idiomático en Angular.
- **Reglas de código:** principios **SOLID**; **sin ORM**; **sin datos falsos, simulados ni quemados** en el código (ni semillas de demostración). En las pruebas, cada prueba crea en una base de datos PostgreSQL real los registros que necesita y los dobles de prueba (por ejemplo, del proveedor de identidad) viven solo en `tests/`.
- **Ramas:** `main` estable y ramas `feat/<modulo>-<descripcion>`, una por fase o funcionalidad.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `chore:`…).
- **Comandos previstos:**
  - Backend: `uv run fastapi dev app/main.py`, `uv run pytest`, `uv run ruff check`, `uv run mypy app`, `uv run python -m app.cli migrar`, `uv run python -m app.cli crear-super-admin --email … --nombre …`.
  - Entorno local completo: `docker compose up -d` (ver «Entorno local con Docker» más abajo).
  - Infraestructura: `infra/desplegar.sh <ambiente> <stack>` (ver `infra/README.md`).
  - Frontend: `npm start`, `npm run build`, `npm test`, `npm run e2e`, `npm run lint`, `npm run api:generate`.
- **Variables de entorno** (`backend/.env.example`, solo nombres, sin valores): `DATABASE_URL` (o, en AWS, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` y `DB_PASSWORD`, estos dos desde el secreto que RDS administra), `AWS_REGION`, `COGNITO_USER_POOL_ID`, `COGNITO_APP_CLIENT_ID`, `CORS_ORIGINS`, `SES_FROM_EMAIL`, `S3_BUCKET`, `SQS_TRABAJOS_URL`, `WOMPI_SECRETS_PREFIX`, `CRON_SECRET`. En AWS, los valores sensibles vienen de **Secrets Manager** inyectados por ECS, y las credenciales de AWS del rol IAM de la tarea; nunca de archivos en el repositorio.
- **Frontend:** `apiUrl`, `cognitoRegion`, `cognitoUserPoolId` y `cognitoClientId` se leen **en tiempo de ejecución** de `/config.json`, que el despliegue genera con las salidas de CloudFormation. Así la misma compilación sirve para cualquier ambiente y no hay identificadores quemados.
- **Versión y actualizaciones del portal:** el despliegue compila el frontend con `--define VERSION_PORTAL` (commit corto y fecha UTC del build), y el portal la muestra como marca de agua en la esquina inferior derecha de todas las pantallas. Como va dentro del JavaScript, muestra el código que el navegador está ejecutando de verdad. Cada despliegue invalida todo CloudFront (`/*`), y el service worker revisa si hay una versión nueva al abrir el portal, al volver a la pestaña y cada 30 minutos. Fuera de producción `config.json` trae `actualizacionAutomatica: true` y la versión nueva se aplica sola; en producción se ofrece con un aviso «Actualizar» para no perder lo que el usuario esté escribiendo.

### Entorno local con Docker

Un solo comando levanta todo, sin perfiles opcionales:

```bash
cp .env.example .env
```

```bash
docker compose up -d
```

- **`.env`:** se copia una vez desde `.env.example`, que trae todas las variables que exige el compose con comentarios y valores de ejemplo **solo para desarrollo local**. El `.env` no se versiona (está en `.gitignore`).
- **`postgres`:** PostgreSQL 16, con los datos en un volumen. La base arranca vacía, sin datos semilla.
- **`localstack`:** emulador de S3 y Secrets Manager (`localstack/localstack`, puerto 4566). Al quedar listo crea el bucket `S3_BUCKET` con `infra/local/localstack/crear-bucket.sh`. Las llaves son las de `.env` (`test`/`test`; LocalStack acepta cualquiera). Se usa LocalStack y no MinIO porque las imágenes oficiales de MinIO dejaron de publicarse en Docker Hub.
- **`api`:** se construye con `backend/Dockerfile`, espera a que `postgres` y `localstack` estén sanos (`depends_on` con `healthcheck`), aplica las migraciones (`python -m app.cli migrar`) y arranca uvicorn. El backend lee de variables de entorno el endpoint de S3 (`S3_ENDPOINT_URL`, dentro de la red del compose), el endpoint con el que firma los enlaces de descarga (`S3_ENDPOINT_PUBLICO_URL`, el que abre el navegador) y las llaves (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`). En AWS no se define ninguna de estas: se usa S3 real y el rol de la tarea.
- **`frontend`:** imagen `node:22` que corre `ng serve --host 0.0.0.0` sobre el código montado de `frontend/`, con recarga en caliente; `node_modules` vive en un volumen y se reinstala solo cuando cambia `package-lock.json`. `frontend/proxy.conf.mjs` reenvía `/api` al servicio `api` por su nombre en la red del compose y arma `/config.json` en tiempo de ejecución con las variables del contenedor, sin escribir archivos ni quemar valores.
- **`pagina-publica`:** el proyecto `landing` (página de venta y páginas públicas de los conjuntos, `/c/<dirección>`) con `ng serve landing`. Usa el mismo `node_modules` y espera a que `frontend` lo instale. `frontend/proxy-landing.conf.mjs` reenvía `/api` al servicio `api` y arma `/config.json` con la dirección del portal. El portal recibe su dirección en `PAGINA_PUBLICA_URL`, para el botón «Abrir la página pública».

| Servicio | URL |
|---|---|
| Frontend | http://localhost:4200 |
| Página pública | http://localhost:4300 (la de cada conjunto en `/c/<dirección>`) |
| API | http://localhost:8000 (salud en `/health`, documentación en `/docs`) |
| Almacenamiento S3 (LocalStack) | http://localhost:4566 (estado en `/_localstack/health`; LocalStack no trae consola web, el bucket se revisa con `docker compose exec localstack awslocal s3 ls s3://<S3_BUCKET> --recursive`) |
| PostgreSQL | `localhost:5432` |

Los puertos de la máquina se cambian en `.env` (`POSTGRES_PUERTO`, `LOCALSTACK_PUERTO`, `API_PUERTO`, `FRONTEND_PUERTO`, `PAGINA_PUBLICA_PUERTO`), por ejemplo si ya tienes un PostgreSQL en el 5432.

- **Inicio de sesión:** Cognito no tiene emulador. Con los marcadores de `.env.example` todo levanta y las páginas públicas funcionan (por ejemplo `/verificar/<código>`), pero para entrar hay que poner en `.env` el `UserPoolId` y el `ClienteWebId` del stack `identity` de `dev`. El primer superadministrador se crea con `docker compose exec api python -m app.cli crear-super-admin --email … --nombre …`.
- **Notificaciones push:** genera un par VAPID propio con `docker compose run --rm api python -m app.cli llaves-vapid` y reemplaza los marcadores de `.env`.
- **Worker:** el servicio `worker` del compose hace lo mismo que el de ECS: genera los PDF (cuentas de cobro, recibos, paz y salvos, certificados…) y despacha los avisos push. Sin él, las descargas responden «El documento aún se está generando».
- **Correos:** en local quedan en la cola de la base (`DESPACHAR_CORREOS=false`); ni el API ni el worker los envían.
- **Mantener el entorno al día mientras programas:** `docker compose up -d --watch` (o `docker compose watch` con el entorno ya arriba) vigila los archivos según la sección `develop.watch` del compose:
  - `api`: un cambio en `backend/app` o `backend/migrations` se copia al contenedor y lo reinicia (al arrancar aplica las migraciones); un cambio en `pyproject.toml`, `uv.lock` o el `Dockerfile` reconstruye la imagen.
  - `worker`: igual que `api` con `backend/app` y las dependencias (las migraciones las aplica el `api`).
  - `frontend`: un cambio en `package-lock.json` reinicia el contenedor, que reinstala `node_modules` antes de volver a servir. El resto del código ya se recarga solo por el montaje.

  Sin `--watch`, después de cambiar el backend o las dependencias hay que correr `docker compose up -d --build`.
- **Cambios en el `.env`:** se aplican con `docker compose up -d` (recrea los servicios afectados). Para empezar de cero, `docker compose down -v` borra la base, el bucket y `node_modules`.
- **Recarga en caliente en macOS o Windows:** si `ng serve` no detecta los cambios en el volumen montado, agrega `--poll 2000` al comando del servicio `frontend`.

---

## 13. Investigación: integraciones y módulos propuestos

Revisión de prensa, conceptos oficiales (DIAN, Ministerio de Vivienda, Consejo Técnico de la Contaduría Pública), fallos judiciales, tesis universitarias y productos del mercado colombiano, para detectar lo que le falta al MVP. **Ninguna propuesta está aprobada todavía**: cada una queda pendiente de decisión.

### 13.1 Lo que la investigación confirma del plan actual

- **Transparencia financiera:** las quejas más citadas son la falta de claridad en el manejo del dinero y la dificultad para contactar a la administración. Una encuesta citada en prensa indica que cerca del 70 % de los copropietarios no recibe informes financieros mensuales. Los informes de transparencia (6.15) atacan este problema.
- **Fraude:** los delitos más frecuentes de administradores son abuso de confianza, hurto agravado, estafa y falsedad en documento privado. Los fallos muestran patrones como ingresos no reportados y **extractos bancarios entregados tarde o no entregados**. La conciliación con el extracto, la llave Bre-B directa, los auditores y la revisión con IA cubren estos patrones.
- **PQRS desde la app:** una tesis encontró que el 93 % de los propietarios encuestados prefiere radicar PQRS por una aplicación (muestra pequeña, solo Bogotá).

### 13.2 Propuestas

| # | Propuesta | Por qué (evidencia) | Recomendación |
|---|---|---|---|
| P1 | **Paz y salvo y certificado de deuda en PDF**, firmados por el administrador, con código de verificación pública | Se piden para vender o arrendar un inmueble. El certificado de deuda firmado por el administrador es el **título ejecutivo** del cobro judicial (Art. 48 Ley 675), y los jueces revisan su contenido literal (capital, intereses y tasa) | **MVP** (Fase 5) |
| P2 | **Fondo de imprevistos** como concepto automático (mínimo 1 % del presupuesto, Art. 35 Ley 675), con saldo propio en los informes | No tenerlo es un incumplimiento legal frecuente. Debe verse separado del resto del dinero | **MVP** (Fase 5) |
| P3 | **Tasa de mora con referencia oficial:** cada mes se carga el interés bancario corriente certificado por la Superintendencia Financiera; si la tasa del conjunto supera 1,5 veces ese valor, se bloquea la facturación y se avisa al consejo | Cobrar por encima de la usura es delito. Hoy el plan solo muestra un recordatorio | **MVP** (Fase 5) |
| P4 | **Trasteos:** solicitud desde la app con fecha, franja, vehículo y datos del personal; la portería la ve en su lista del día | Es una fricción diaria en portería. La administración **no puede impedir un trasteo por deudas**, así que el sistema no debe bloquearlo por mora | **MVP** (Fase 3) |
| P5 | **Facturación electrónica solo para ingresos gravados**, con un proveedor tecnológico autorizado por la DIAN (integración por API) | La DIAN dice que las cuotas de administración **no** requieren factura, pero cuando el conjunto **explota económicamente zonas comunes** se causa IVA y debe facturar. El cobro de parqueadero a visitantes y el alquiler de zonas comunes a terceros podrían entrar en ese caso | **Validar con un contador antes de lanzar el cobro de parqueadero**. Mientras tanto, interfaz definida y entrega en la Fase 4 o 5 si el concepto lo confirma |
| P6 | **Exportación contable** (CSV o API) de ingresos, pagos y egresos hacia el software del contador (Siigo, World Office, Helisa), con un mapeo de cuentas del PUC por conjunto | La contabilidad completa está fuera del alcance, pero todo conjunto tiene contador. Sin exportación se digita dos veces y aparecen diferencias | **MVP** (Fase 7), solo exportación |
| P7 | **WhatsApp real** para mensajes de servicio (paquete recibido, visita en portería, recordatorio y confirmación de pago) por WhatsApp Cloud API, con plantillas aprobadas y autorización del residente | Es el canal que usan los residentes. Los mensajes de servicio cuestan del orden de decenas de pesos cada uno, según proveedores | **MVP** para plantillas de servicio; el costo se carga por conjunto o se incluye por tramos en el plan |
| P8 | **Recaudo referenciado por unidad** (por ejemplo, el convenio de recaudo del banco del conjunto) y lectores de extracto para los bancos más usados | Los bancos ofrecen identificar cada pago por una referencia, lo que permite conciliar automáticamente los pagos por transferencia, PSE o corresponsal | **MVP**: referencia por unidad y formatos de Bancolombia y Davivienda. Otros bancos después |
| P9 | **Proceso de sanciones de convivencia con debido proceso:** queja, citación a descargos, decisión, recurso y, si queda en firme, multa como concepto de cobro | Las sanciones deben estar en el reglamento o en el manual de convivencia y respetar el debido proceso (Art. 59 Ley 675). El **comité de convivencia no puede imponer sanciones**; las impone la asamblea o el consejo, según el reglamento. Se anulan multas por no seguir el procedimiento | **Hecho en la Fase 6** (proceso completo y multa en firme) y **la Fase 19** (restricción del uso de zonas comunes no esenciales) |
| P10 | **Mascotas:** carné de vacunación y, para razas potencialmente peligrosas, póliza de responsabilidad civil vigente, con alerta de vencimiento | Se exigen por ley. Las mascotas **no se pueden prohibir** en zonas comunes (Ley 2054 de 2020), solo regular | **MVP** (campos y alertas en la Fase 2) |
| P11 | **Revisor fiscal** como rol externo de solo lectura, designado con acta | Es obligatorio en conjuntos comerciales o mixtos y opcional en los residenciales, según decida la asamblea | **MVP**: rol con los permisos del auditor, sin sorteo |
| P12 | **Mantenimientos y vencimientos:** calendario de mantenimiento preventivo (ascensores, bombas, extintores, tanques), contratos de proveedores y la póliza obligatoria de zonas comunes (Art. 15 Ley 675), con alertas | Es parte de la gestión del administrador y del informe a la asamblea. Una póliza vencida es un riesgo para todos los propietarios | **Después del MVP**. En el MVP, solo el vencimiento de la póliza de zonas comunes |
| P13 | **Asambleas virtuales:** registro de poderes, quórum en tiempo real y votación | Es la funcionalidad estrella de los competidores. Los fallos exigen que el quórum se mantenga durante toda la sesión y que conste en el acta, y que se respete el sistema de votación del reglamento (coeficiente o unidad) | **Hecho en la Fase 15**: convocatoria, poderes, asistencia, quórum en vivo y votaciones con constancia del quórum. La videollamada sigue siendo externa |
| P14 | **Citofonía por la app:** llamada de la portería al celular del residente | Varias soluciones del mercado la ofrecen y reemplaza el citófono físico | **Después del MVP**; hoy está cubierto con la notificación al residente |
| P15 | **Lectura de placas (LPR)** integrada a parqueaderos | Ya estaba fuera del alcance; se confirma como una integración con hardware de terceros | **Después del MVP**, sin cambios |

**Decisión:** entran al MVP todas las propuestas, salvo **P13** (asambleas virtuales) y **P15** (lectura de placas), que quedan pendientes. P13 se construyó después, en la Fase 15. **P7** se reemplaza por notificaciones push y correo (sección 6.25) mientras se define el canal; WhatsApp queda pendiente. P9, P12 y P14 entran completas al MVP.

### 13.3 Riesgos detectados

- **IVA y facturación del parqueadero de visitantes y del alquiler de zonas comunes (P5):** es el principal riesgo legal del plan actual. Hay que pedir un concepto a un contador o asesor tributario antes de activar estos cobros en producción.
- **Datos de placas y videovigilancia:** se rigen por la Ley 1581. Si se integra LPR, debe haber avisos visibles y autorización de la asamblea.
- **Cifras de prensa y proveedores:** las cifras de mercado (residentes en propiedad horizontal, costos de WhatsApp, porcentajes de encuestas) vienen de prensa o de proveedores y deben verificarse antes de usarlas en material comercial.

### 13.4 Fuentes principales

- DIAN, [Concepto 106 de 2022](https://normograma.dian.gov.co/dian/compilacion/docs/pdf/concepto_tributario_dian_0000106_2022.pdf) y [Oficio 1048 (906442) de 2022](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_906442_2022.htm) (facturación en propiedad horizontal).
- Ministerio de Vivienda: conceptos sobre [interés de mora](https://www.minvivienda.gov.co/sites/default/files/conceptos_juridicos/interes-por-mora.pdf), [reuniones virtuales](https://minvivienda.gov.co/sites/default/files/conceptos_juridicos/2024ee0040900-reuniones-virtuales-propiedad-horizontal.pdf), [quórum](https://www.minvivienda.gov.co/sites/default/files/conceptos_juridicos/2024ee0044176-consejo-y-quorum-en-las-asambleas-generales.pdf) y [revisoría fiscal](https://www.minvivienda.gov.co/sites/default/files/conceptos_juridicos/2024ee0030294.pdf).
- CTCP, [Concepto 0291 de 2025](https://incp.org.co/wp-content/uploads/2025/12/Concepto-0291-de-2025-CTCP.pdf) (NIIF en conjuntos residenciales).
- [Responsabilidad penal de los administradores de propiedad horizontal](https://www.affirmalegal.com/blog/responsabilidad-penal-administrador-propiedad-horizontal/) (Affirma Legal).
- [Conflictos en conjuntos residenciales y soluciones tecnológicas](https://www.elcolombiano.com/tecnologia/conflictos-en-conjuntos-residenciales-soluciones-tecnologicas-JG27562975) (El Colombiano).
- [Sanciones sin debido proceso](https://www.elpais.com.co/economia/le-pusieron-multa-en-su-conjunto-la-ley-prohibe-sanciones-sin-respetar-el-debido-proceso-2832.html) (El País) y [comité de convivencia](https://www.gerencie.com/comite-de-convivencia-en-la-propiedad-horizontal.html) (Gerencie).
- [Fondo de imprevistos](https://blog.bancolombia.com/negocios/fondo-de-imprevistos-propiedad-horizontal-preguntas-frecuentes/) y [recaudo para administraciones](https://www.bancolombia.com/tu360/administraciones) (Bancolombia).
- [Trasteos en conjuntos residenciales](https://colombiamove.com/blog/trasteos-conjuntos-residenciales-permisos-horarios-danos/) (Colombia Move).
- Mercado: [Propiedata](https://www.portafolio.co/mis-finanzas/vivienda/propiedata-app-que-permite-gestionar-conjuntos-residenciales-y-hacer-asambleas-552711), [Wihom](https://www.valoraanalitik.com/?p=129693), [Vecindapp](https://www.infobip.com/es/cliente/vecindapp), [Comunidad Feliz](https://www.xataka.com.co/aplicaciones/buenas-noticias-para-residentes-conjuntos-residenciales-colombia-esta-plataforma-internacional-llega-para-facilitar-administracion-digitalizar-propiedad-horizontal-pais).

### 13.5 Análisis: WhatsApp frente a notificaciones push

| Canal | Costo para tuCasa | Alcance | Limitaciones |
|---|---|---|---|
| **Web Push** | Prácticamente cero (lo entregan los servicios de Google, Apple y Mozilla) | Todo residente que instale la PWA y dé permiso | En iPhone exige instalar la app en la pantalla de inicio; si el usuario no la abre ni da permiso, no llega |
| **Correo (SES)** | Del orden de USD 0,10 por cada 1.000 correos | Todos los usuarios (el correo es su usuario de acceso) | No es inmediato en la práctica; sirve para evidencia |
| **WhatsApp (Cloud API)** | Cobro por mensaje de plantilla. Según proveedores, un mensaje de servicio cuesta del orden de COP 20 a 30 en Colombia; los de marketing, varias veces más. Las respuestas dentro de una conversación abierta por el usuario no se cobran | Casi todos los residentes | Plantillas aprobadas por Meta, autorización expresa del residente (Ley 1581), verificación del negocio y número dedicado |

**Estimación para un conjunto de 300 viviendas:** con unos 4 avisos por vivienda al mes (paquetes, visitas, recordatorio de pago), son unos 1.200 mensajes, del orden de **COP 25.000 a 40.000 mensuales** por conjunto, más el costo del proveedor si no se usa la API directa de Meta. Para tuCasa, asumirlo en todos los conjuntos sería un costo variable que crece con el uso.

**Recomendación:**

1. **MVP con push y correo**, midiendo cuántos residentes activan push y cuántos avisos se leen.
2. Si la adopción de push es baja, ofrecer **WhatsApp como complemento opcional pagado por el conjunto** (un valor fijo por vivienda o una bolsa de mensajes en la suscripción), solo para mensajes de servicio y nunca de marketing, con autorización de cada residente.
3. Mientras tanto, el residente puede compartir el QR de una visita por WhatsApp desde su propio celular, sin costo para nadie.

*Las cifras de costo de WhatsApp vienen de proveedores y cambian con frecuencia; hay que confirmarlas con la tarifa oficial de Meta antes de ofrecer el complemento.*

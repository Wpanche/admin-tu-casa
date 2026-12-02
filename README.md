# tuCasa — Administración de Propiedad Horizontal (Colombia)

> **Estado:** planeación. Este repositorio aún no contiene código; este documento es la hoja de ruta del MVP.

tuCasa es una plataforma SaaS **multi-tenant** para la gestión operativa, financiera y comunitaria de conjuntos residenciales y edificios sometidos al régimen de Propiedad Horizontal en Colombia.

- **Ley 675 de 2001** — Régimen de Propiedad Horizontal (coeficientes, expensas, asamblea).
- **Ley 1581 de 2012** — Protección de Datos Personales (Habeas Data).

**Arquitectura:** frontend **Angular** (SPA/PWA) + backend **FastAPI** (API REST) + **PostgreSQL**.

---

## Tabla de contenido

1. [Visión y principios](#1-visión-y-principios)
2. [Alcance del MVP](#2-alcance-del-mvp)
3. [Stack tecnológico](#3-stack-tecnológico)
4. [Roles y control de acceso](#4-roles-y-control-de-acceso-rbac)
5. [Modelo de datos](#5-modelo-de-datos)
6. [Reglas de negocio](#6-reglas-de-negocio)
7. [Arquitectura y estructura del proyecto](#7-arquitectura-y-estructura-del-proyecto)
8. [Plan de construcción por fases](#8-plan-de-construcción-por-fases)
9. [Criterios de aceptación (Definition of Done)](#9-criterios-de-aceptación-definition-of-done)
10. [Ajustes al requerimiento original](#10-ajustes-al-requerimiento-original)
11. [Decisiones pendientes](#11-decisiones-pendientes)
12. [Convenciones de desarrollo](#12-convenciones-de-desarrollo)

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
| 0 | Núcleo: conjuntos, unidades, residentes, vehículos, mascotas, autenticación y Habeas Data | Admin | Base |
| 1 | Portería y control de acceso (QR, visitas, correspondencia, minuta) | Guarda, Residente | **Alta** |
| 2 | Cartera y recaudo (cuentas de cobro, mora, pagos, conciliación) | Admin, Residente | **Alta** |
| 3 | Comunicados y PQRS | Admin, Residente | Media |
| 4 | Zonas comunes y reservas | Admin, Residente | Media |
| 5 | Repositorio documental | Admin, Residente | Media |

**Fuera del alcance del MVP:** contabilidad completa (PUC y causación), facturación electrónica DIAN, asambleas virtuales con votación por coeficiente, nómina, app nativa, integración real con pasarelas de pago y WhatsApp (estas quedan como *stubs* con interfaz definida).

---

## 3. Stack tecnológico

### Frontend

| Capa | Tecnología | Notas |
|---|---|---|
| Framework | **Angular** (última versión estable) + **TypeScript** en modo `strict` | Componentes *standalone*, **signals**, detección de cambios *zoneless*, control de flujo nativo (`@if`, `@for`) |
| UI | **Tailwind CSS** + **Angular Material / CDK** | Ver [decisiones pendientes](#11-decisiones-pendientes) |
| Formularios | Reactive Forms tipados | Validación espejo de los esquemas del backend |
| Cliente HTTP | Cliente TypeScript **generado desde el OpenAPI** de FastAPI | Tipos de extremo a extremo sin duplicarlos a mano |
| PWA | `@angular/pwa` (service worker) | Instalable en las tablets de portería y en los celulares |
| QR | `angularx-qrcode` (generar) + `@zxing/ngx-scanner` (escanear con la cámara) | |
| Pruebas | **Vitest** (unitarias) + **Playwright** (E2E) | |

### Backend

| Capa | Tecnología | Notas |
|---|---|---|
| Framework | **FastAPI** sobre **Python 3.12+** | API REST versionada en `/api/v1`, documentación OpenAPI automática |
| ORM | **SQLAlchemy 2.x** (async) | |
| Migraciones | **Alembic** | |
| Validación | **Pydantic v2** | Esquemas de entrada y salida por módulo |
| Autenticación | **OAuth2 password flow + JWT** (access token corto + refresh token) | Hash de contraseñas con Argon2 (`pwdlib`) |
| Base de datos | **PostgreSQL** (Supabase o Neon) | Zona horaria de negocio: `America/Bogota` |
| Archivos | **S3 / Supabase Storage** (`boto3`) | Buckets privados y URLs firmadas: comprobantes, fotos de paquetes y minuta, PDFs |
| Email | **Resend** (SDK de Python) | Detrás de `NotificationService` |
| WhatsApp / Push | Interfaz abstracta en `NotificationService` | Lista para Twilio o WhatsApp Cloud API |
| Pagos | Carga manual de comprobante + webhook desacoplado | Listo para Wompi o ePayco (PSE, Nequi, Daviplata) |
| Tareas programadas | Endpoints `/api/v1/cron/*` protegidos con `CRON_SECRET`, invocados por un programador externo | Evita duplicar ejecuciones con varios *workers* |
| Gestión de dependencias | **uv** | |
| Calidad | **ruff** (lint y formato) + **mypy** + **pytest** | |

### Infraestructura local

- `docker-compose.yml` con PostgreSQL y MinIO (S3 local) para desarrollo.

---

## 4. Roles y control de acceso (RBAC)

Un usuario puede tener roles distintos en conjuntos distintos. El rol se resuelve por **membresía** (`Membership`) y nunca solo por usuario.

| Rol | Código | Permisos principales | Restricciones |
|---|---|---|---|
| Super Admin | `SUPER_ADMIN` | Crear conjuntos, gestionar suscripciones SaaS, ver métricas globales | Rol de plataforma, no de conjunto |
| Administrador PH | `ADMIN` | CRUD de unidades, residentes, cartera, comunicados, zonas comunes, PQRS, documentos y reportes | Solo sobre sus conjuntos |
| Guarda / Portería | `GUARD` | Visitantes, validación de QR, correspondencia y domicilios, minuta | **Sin información financiera**, sin teléfonos completos |
| Residente / Propietario | `RESIDENT` | Estado de cuenta, comprobantes, QR de invitados, reservas, PQRS | Solo datos de **su** unidad |

### Matriz de permisos por recurso

| Recurso | ADMIN | GUARD | RESIDENT |
|---|---|---|---|
| Unidades y residentes | CRUD | Lectura limitada (torre, número, nombres autorizados) | Su unidad |
| Vehículos y mascotas | CRUD | Lectura (placa, tipo) | CRUD de su unidad |
| Autorizaciones de visita (QR) | Lectura | Validar | CRUD propias |
| Registro de accesos | Lectura | Crear y actualizar salida | Lectura de su unidad |
| Correspondencia | Lectura | Crear y entregar | Lectura de su unidad |
| Minuta | Lectura | Crear y leer | — |
| Cuentas de cobro y pagos | CRUD, aprobar o rechazar | — | Lectura propia, subir comprobante |
| Comunicados | CRUD | Lectura | Lectura |
| PQRS | Gestionar y responder | — | Crear y responder las propias |
| Zonas comunes y reservas | Configurar y aprobar | Lectura del día | Reservar y cancelar las propias |
| Documentos PH | CRUD | — | Lectura (si `visible_para_residentes`) |

### Estrategia de aislamiento

1. **El backend es la única autoridad.** Los *guards* de rutas en Angular solo mejoran la experiencia; la seguridad real vive en FastAPI.
2. **Contexto de tenant por petición:** el frontend envía el conjunto activo en el encabezado `X-Conjunto-Id`. La dependencia `get_tenant_context()` valida que el usuario tenga una membresía activa en ese conjunto y devuelve `TenantContext(user, conjunto_id, rol, unidad_ids)`.
3. **Autorización declarativa:** cada endpoint declara `Depends(require_roles("ADMIN", ...))`.
4. **Filtro automático:** los repositorios aplican `conjunto_id` en todas las consultas de modelos *tenant-scoped* (con `with_loader_criteria` de SQLAlchemy), y los de residente filtran además por sus `unidad_ids`.
5. **Defensa en profundidad (opcional en el MVP):** políticas RLS de PostgreSQL con `SET LOCAL app.conjunto_id` por transacción.

---

## 5. Modelo de datos

Se implementa con modelos de **SQLAlchemy 2.x** en `backend/app/models/` y migraciones de **Alembic**. Todas las tablas transaccionales llevan `conjunto_id` con índice. Montos en `NUMERIC(14,2)` (pesos colombianos; `Decimal` en Python, nunca `float`), coeficientes en `NUMERIC(7,4)` y todos los `id` en UUID. Nombres de tablas y columnas en `snake_case`.

### 5.1 Núcleo multi-tenant y copropiedad

| Entidad | Campos clave |
|---|---|
| **Conjunto** | `nombre`, `nit`, `direccion`, `ciudad`, `telefono`, `tasa_interes_mora_mensual`, `dia_limite_pago`, `logo_url`, `activo` |
| **Unidad** | `conjunto_id`, `torre_bloque`, `numero`, `tipo` (APARTAMENTO, CASA, LOCAL, PARQUEADERO), `coeficiente`, `estado_cartera` (AL_DIA, EN_MORA), `activa`. Única por `(conjunto_id, torre_bloque, numero)` |
| **User** | `email` (único), `telefono`, `nombre_completo`, `documento_identidad`, `password_hash`, `acepto_habeas_data`, `fecha_habeas_data`, `es_super_admin` |
| **Membership** | `user_id`, `conjunto_id`, `unidad_id?`, `rol` (ADMIN, GUARD, RESIDENT), `tipo_residente?` (PROPIETARIO, ARRENDATARIO, FAMILIAR), `activo` |
| **Invitacion** | `conjunto_id`, `email`, `rol`, `unidad_id?`, `token` (único), `expira_en`, `usada_en?`. Alimenta el registro por invitación |
| **Vehiculo** | `conjunto_id`, `unidad_id`, `placa`, `tipo` (CARRO, MOTO, BICICLETA), `marca_color` |
| **Mascota** | `conjunto_id`, `unidad_id`, `nombre`, `especie`, `raza` |

### 5.2 Portería y control de acceso

| Entidad | Campos clave |
|---|---|
| **AutorizacionVisita** | `unidad_id`, `creado_por_id`, `nombre_visitante`, `documento_visitante`, `placa_vehiculo?`, `codigo_qr` (UUID único), `fecha_inicio`, `fecha_fin`, `estado` (PENDIENTE, USADO, EXPIRADO, CANCELADO) |
| **RegistroAcceso** | `unidad_id`, `guarda_id`, `autorizacion_id?`, `tipo` (VISITANTE, DOMICILIO, PROVEEDOR), `nombre_persona`, `documento`, `placa`, `observaciones`, `hora_entrada`, `hora_salida?` |
| **Correspondencia** | `unidad_id`, `guarda_id`, `tipo` (PAQUETE, SOBRE, DOMICILIO, RECIBO_PUBLICO), `remitente`, `foto_url?`, `estado` (EN_PORTERIA, ENTREGADO), `fecha_recepcion`, `fecha_entrega?`, `recibido_por_nombre?` |
| **MinutaBitacora** | `guarda_id`, `categoria` (NOVEDAD, RONDA, INCIDENTE, ENTREGA_TURNO), `descripcion`, `foto_url?` |

### 5.3 Cartera y recaudo

| Entidad | Campos clave |
|---|---|
| **ConceptoCobro** | `nombre`, `calculo_por_coeficiente`, `valor_base` (presupuesto mensual si es por coeficiente, valor fijo si no), `activo` |
| **CuentaCobro** | `unidad_id`, `periodo` (`YYYY-MM`), `fecha_emision`, `fecha_vencimiento`, `valor_capital`, `valor_interes_mora`, `valor_total`, `saldo_pendiente`, `estado` (PENDIENTE, PAGO_PARCIAL, PAGADA, VENCIDA). Única por `(unidad_id, periodo)` |
| **CuentaCobroItem** | `cuenta_cobro_id`, `concepto_cobro_id`, `descripcion`, `valor`. Desglose por concepto |
| **Pago** | `unidad_id`, `cuenta_cobro_id?`, `registrado_por_id`, `monto`, `metodo` (PSE, NEQUI, DAVIPLATA, TRANSFERENCIA, EFECTIVO), `referencia`, `comprobante_url?`, `estado` (EN_REVISION, APROBADO, RECHAZADO), `observacion_admin?`, `fecha_pago`, `proveedor_externo?`, `id_externo?` (único, para que el webhook sea idempotente) |
| **AplicacionPago** | `pago_id`, `cuenta_cobro_id`, `monto_interes`, `monto_capital`. Traza cómo se imputó cada pago |

### 5.4 Comunicación y PQRS

| Entidad | Campos clave |
|---|---|
| **Comunicado** | `autor_id`, `titulo`, `contenido` (Markdown), `categoria` (GENERAL, MANTENIMIENTO, SEGURIDAD, ASAMBLEA), `adjunto_url?`, `fijado` |
| **Pqrs** | `unidad_id`, `creado_por_id`, `radicado` (ej. `PQRS-2026-0042`, único por conjunto), `tipo` (PETICION, QUEJA, RECLAMO, SUGERENCIA), `asunto`, `descripcion`, `evidencia_url?`, `estado` (ABIERTO, EN_PROCESO, RESUELTO, CERRADO) |
| **PqrsMensaje** | `pqrs_id`, `autor_id`, `mensaje`, `es_respuesta_oficial` |
| **Consecutivo** | `conjunto_id`, `tipo`, `anio`, `ultimo`. Genera radicados sin colisiones bajo concurrencia (`SELECT … FOR UPDATE`) |

### 5.5 Zonas comunes

| Entidad | Campos clave |
|---|---|
| **ZonaComun** | `nombre`, `descripcion`, `capacidad`, `valor_alquiler`, `requiere_aprobacion`, `bloquear_si_en_mora`, `horario_apertura`, `horario_cierre`, `activa` |
| **ReservaZona** | `zona_comun_id`, `unidad_id`, `solicitante_id`, `fecha_reserva`, `hora_inicio`, `hora_fin`, `estado` (PENDIENTE_PAGO, CONFIRMADA, RECHAZADA, CANCELADA), `acepto_reglamento` |

### 5.6 Documentos y auditoría

| Entidad | Campos clave |
|---|---|
| **DocumentoPH** | `titulo`, `categoria` (REGLAMENTO_PH, MANUAL_CONVIVENCIA, ACTA_ASAMBLEA, ESTADOS_FINANCIEROS), `archivo_url`, `visible_para_residentes` |
| **AuditLog** | `conjunto_id`, `user_id`, `accion`, `entidad`, `entidad_id`, `datos` (JSONB). Registra la aprobación y el rechazo de pagos, los cambios de coeficientes y la generación de cartera |

### Diagrama de relaciones (simplificado)

```
Conjunto 1─* Unidad 1─* (Vehiculo, Mascota, CuentaCobro, Pago, AutorizacionVisita,
   │              │        RegistroAcceso, Correspondencia, Pqrs, ReservaZona)
   │              └─* Membership *─1 User
   ├─* ConceptoCobro ─* CuentaCobroItem *─1 CuentaCobro ─* AplicacionPago *─1 Pago
   ├─* ZonaComun 1─* ReservaZona
   ├─* Comunicado, DocumentoPH, MinutaBitacora
   └─* Pqrs 1─* PqrsMensaje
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

### 6.3 Mora e intereses

- Una unidad pasa a `EN_MORA` si tiene al menos una `CuentaCobro` con `fecha_vencimiento < hoy` y `saldo_pendiente > 0`. En caso contrario queda `AL_DIA`.
- El `estado_cartera` se recalcula al aprobar pagos, al generar facturación y en un cron diario.
- El interés de mora se calcula sobre el **capital vencido**, sin cobrar intereses sobre intereses, con `Conjunto.tasa_interes_mora_mensual`. La tasa configurada no puede superar el tope legal (Art. 30 Ley 675: 1,5 veces el interés bancario corriente, sin exceder la usura). Por eso hay que validar la tasa al configurarla.

### 6.4 Pagos e imputación

1. Un comprobante subido por el residente crea un `Pago` en `EN_REVISION`. **No descuenta saldo.**
2. Cuando el ADMIN lo **aprueba**, en una sola transacción atómica:
   - se imputa el monto a las cuentas con saldo, **de la más antigua a la más reciente**;
   - dentro de cada cuenta se abona **primero a intereses y luego a capital** (Art. 1653 del Código Civil);
   - se registran filas en `AplicacionPago` y se actualizan `saldo_pendiente` y el `estado` de cada cuenta;
   - un excedente queda como **saldo a favor** de la unidad;
   - se recalcula `Unidad.estado_cartera` y se escribe en `AuditLog`.
3. Si lo **rechaza**, `observacion_admin` es obligatoria y se notifica al residente.
4. El webhook de pasarela (`POST /api/v1/webhooks/pagos`) valida la firma, es idempotente por `id_externo` y crea pagos ya `APROBADO`, que pasan por la misma rutina de imputación.

### 6.5 Zonas comunes

- Si `ZonaComun.bloquear_si_en_mora` es verdadero y la unidad está `EN_MORA`, el **backend** rechaza la reserva (HTTP 409) con un mensaje claro ("Tu unidad presenta saldo vencido; ponte al día para reservar").
- La reserva se valida en el servidor: no puede cruzarse con otras reservas activas de la misma zona, debe caer dentro del horario de la zona y requiere `acepto_reglamento`.
- Si `requiere_aprobacion` o `valor_alquiler > 0`, la reserva nace en `PENDIENTE_PAGO`. En caso contrario nace `CONFIRMADA`.

### 6.6 Portería

- Al validar un QR se comprueba que exista, que pertenezca al conjunto del guarda, que esté `PENDIENTE` y que la hora actual esté dentro de `[fecha_inicio, fecha_fin]`. Si todo cuadra, pasa a `USADO` y se crea `RegistroAcceso` en la misma transacción.
- Las autorizaciones vencidas pasan a `EXPIRADO` (cron, o al consultarlas).
- Registrar correspondencia dispara `NotificationService.notify_package_arrival()`.

### 6.7 Habeas Data y privacidad (Ley 1581 de 2012)

- En el primer inicio de sesión, el backend responde `403 HABEAS_DATA_REQUERIDO` en todos los endpoints (salvo los de aceptación y perfil) hasta que el usuario acepte explícitamente la política de tratamiento de datos. El frontend redirige a la pantalla de consentimiento. Se guardan `acepto_habeas_data` y `fecha_habeas_data` (y la versión de la política).
- El **GUARD** nunca recibe del API teléfonos completos (se enmascaran, ej. `300 *** **45`) ni saldos: los esquemas Pydantic de salida para portería excluyen esos campos. Solo ve los nombres autorizados y un botón **"Notificar vía App/WhatsApp"**, que se ejecuta en el servidor.
- Los archivos (comprobantes, evidencias) se sirven solo con URLs firmadas de corta duración.

---

## 7. Arquitectura y estructura del proyecto

Monorepo con dos aplicaciones independientes:

```
admin-tu-casa/
├── frontend/                 # Angular
├── backend/                  # FastAPI
├── docker-compose.yml        # PostgreSQL + MinIO para desarrollo
└── README.md
```

### 7.1 Backend (FastAPI)

```
backend/
├── pyproject.toml                    # Dependencias con uv
├── alembic.ini
├── alembic/versions/                 # Migraciones
├── app/
│   ├── main.py                       # App FastAPI, CORS, routers, manejo de errores
│   ├── core/
│   │   ├── config.py                 # Settings (pydantic-settings) desde variables de entorno
│   │   ├── security.py               # JWT, hash de contraseñas
│   │   └── money.py                  # Decimal, redondeo y mayor residuo
│   ├── db/
│   │   ├── session.py                # Engine y AsyncSession
│   │   └── base.py                   # Base declarativa, mixins (id, timestamps, TenantMixin)
│   ├── models/                       # Modelos SQLAlchemy por módulo
│   ├── schemas/                      # Esquemas Pydantic (entrada/salida) por módulo y rol
│   ├── api/
│   │   ├── deps.py                   # get_db, get_current_user, get_tenant_context, require_roles
│   │   └── v1/
│   │       ├── auth.py               # login, refresh, invitaciones, habeas data
│   │       ├── conjuntos.py          # SUPER_ADMIN
│   │       ├── unidades.py           # unidades, residentes, vehículos, mascotas, CSV
│   │       ├── porteria.py           # QR, accesos, correspondencia, minuta
│   │       ├── cartera.py            # conceptos, cuentas de cobro, pagos, conciliación
│   │       ├── comunicados.py
│   │       ├── documentos.py
│   │       ├── zonas_comunes.py
│   │       ├── pqrs.py
│   │       ├── dashboard.py          # KPIs
│   │       ├── webhooks.py           # Wompi / ePayco (stub)
│   │       └── cron.py               # generar-cartera, recalcular-mora, expirar-qr
│   ├── services/
│   │   ├── cartera_service.py        # Coeficientes, facturación, mora, imputación
│   │   ├── porteria_service.py       # Tokens QR, accesos, correspondencia
│   │   ├── reservas_service.py       # Disponibilidad y bloqueo por mora
│   │   ├── pqrs_service.py           # Radicados y flujo de estados
│   │   ├── storage_service.py        # Subida y URLs firmadas
│   │   └── notification_service.py   # Email / WhatsApp / Push
│   └── repositories/                 # Acceso a datos con filtro de tenant
├── scripts/
│   └── seed.py                       # "Conjunto Residencial Los Arrayanes"
└── tests/
    ├── unit/                         # Servicios: cartera, reservas, porteria
    └── api/                          # Endpoints y aislamiento multi-tenant
```

**Patrones del backend:**

- Los routers solo validan (Pydantic), autorizan (dependencias) y delegan en `services/`.
- Toda mutación financiera ocurre en una sola transacción (`async with session.begin()`).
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
│   │   │   ├── auth/                        # AuthService (signals), tokens, refresh
│   │   │   ├── tenant/                      # Conjunto activo (signal) + selector
│   │   │   ├── interceptors/                # Bearer token, X-Conjunto-Id, manejo de errores
│   │   │   └── guards/                      # authGuard, roleGuard, habeasDataGuard
│   │   ├── shared/                          # Componentes UI, pipes (moneda COP, fechas), directivas
│   │   ├── layout/                          # Shell con sidebar según rol
│   │   └── features/
│   │       ├── auth/                        # login, registro por invitación, habeas data
│   │       ├── admin/
│   │       │   ├── dashboard/               # KPIs: % recaudo, morosos, PQRS abiertas, accesos hoy
│   │       │   ├── unidades/                # Torres, unidades, coeficientes, residentes, CSV
│   │       │   ├── cartera/                 # Generación masiva y conciliación
│   │       │   ├── comunicados/
│   │       │   ├── documentos/
│   │       │   ├── zonas-comunes/
│   │       │   └── pqrs/
│   │       ├── porteria/
│   │       │   ├── inicio/                  # Escanear QR / registrar visita / paquetes
│   │       │   ├── correspondencia/
│   │       │   └── minuta/
│   │       └── residente/
│   │           ├── inicio/                  # Estado de cuenta, paquetes, avisos
│   │           ├── accesos/                 # QR de invitados + historial
│   │           ├── pagos/
│   │           ├── reservas/
│   │           ├── documentos/
│   │           └── pqrs/
│   └── environments/
└── e2e/                                     # Playwright
```

### 7.3 Rutas del frontend

| Ruta | Rol | Contenido |
|---|---|---|
| `/login` | Público | Inicio de sesión |
| `/registro/:token` | Público | Registro por invitación |
| `/habeas-data` | Autenticado | Consentimiento obligatorio |
| `/` | Autenticado | Redirección según el rol en el conjunto activo |
| `/admin/**` | ADMIN | Dashboard, unidades, cartera, comunicados, documentos, zonas comunes, PQRS |
| `/porteria/**` | GUARD | Inicio rápido, correspondencia, minuta |
| `/residente/**` | RESIDENT | Inicio, accesos, pagos, reservas, documentos, PQRS |

### 7.4 Flujo de contrato API → frontend

1. FastAPI publica `/openapi.json`.
2. Un script (`npm run api:generate`) genera el cliente TypeScript en `frontend/src/app/core/api/`.
3. Si el contrato cambia, el frontend deja de compilar hasta ajustarse: los tipos nunca se desincronizan.

---

## 8. Plan de construcción por fases

Cada fase cierra con el frontend compilando (`ng build`), el backend pasando `ruff`, `mypy` y `pytest`, y las pruebas de la fase en verde.

### Fase 1 — Cimientos, base de datos y multi-tenancy

- [ ] Monorepo con `docker-compose.yml` (PostgreSQL + MinIO).
- [ ] Backend: proyecto FastAPI con uv, configuración, SQLAlchemy async, Alembic, ruff, mypy y pytest.
- [ ] Modelos completos (sección 5) con índices y restricciones únicas, y migración inicial.
- [ ] Autenticación JWT (login, refresh), `get_tenant_context` y `require_roles`.
- [ ] Endpoint y bloqueo de Habeas Data (`403 HABEAS_DATA_REQUERIDO`).
- [ ] `scripts/seed.py`: "Conjunto Residencial Los Arrayanes" con 2 torres, 20 apartamentos con coeficientes que suman 100 %, 1 admin, 1 guarda y 3 residentes (al día, en mora y con pago en revisión).
- [ ] Frontend: proyecto Angular (standalone, zoneless, strict) con Tailwind, Angular Material, ESLint y Vitest.
- [ ] Generación del cliente desde OpenAPI, interceptores (token, `X-Conjunto-Id`, errores) y guards.
- [ ] Login, pantalla de Habeas Data, selector de conjunto y shell con sidebar según rol.
- [ ] Prueba de aislamiento en el API: un residente no accede a datos de otra unidad ni de otro conjunto.

### Fase 2 — Censo y administración de unidades

- [ ] API y pantallas de CRUD de torres y unidades, edición de coeficientes.
- [ ] Indicador visual de la suma de coeficientes (100 %) con alerta de desfase.
- [ ] Importación de unidades por CSV con vista previa y validación fila a fila.
- [ ] Invitaciones por email para asignar propietarios, arrendatarios, familiares y guardas.
- [ ] Gestión de vehículos y mascotas por unidad.
- [ ] Repositorio documental (`DocumentoPH`) con subida de PDFs y visibilidad para residentes.

### Fase 3 — Portería y control de acceso (prioridad operativa)

- [ ] Residente: crear `AutorizacionVisita`, ver el QR (`angularx-qrcode`), compartirlo por WhatsApp y consultar el historial.
- [ ] Portería (optimizada para tablet, PWA):
  - [ ] Buscador instantáneo por torre y apartamento o por placa.
  - [ ] Escaneo con cámara (`@zxing/ngx-scanner`) y validación de QR, que crea `RegistroAcceso`.
  - [ ] Registro manual de visita, domicilio o proveedor, y marcación de salida.
  - [ ] Registro rápido de paquetes y domicilios (3 clics o menos) con foto opcional y notificación.
  - [ ] Inventario de correspondencia pendiente y entrega.
  - [ ] Minuta digital con filtros por fecha y categoría.
- [ ] `NotificationService` con Resend y un stub de WhatsApp.
- [ ] Esquemas de salida para GUARD con datos sensibles enmascarados.

### Fase 4 — Cartera y recaudo

- [ ] Configuración de conceptos de cobro, tasa de mora (con validación del tope) y día límite.
- [ ] `cartera_service.py`: facturación mensual idempotente, distribución por mayor residuo e intereses de mora.
- [ ] Endpoints de cron para generación de cartera y recálculo diario de mora.
- [ ] Residente: listado y detalle de cuentas de cobro (vista imprimible o PDF) y subida de comprobante.
- [ ] Admin: bandeja de conciliación para aprobar o rechazar, con imputación atómica (intereses → capital, más antigua primero) y `AuditLog`.
- [ ] Stub del webhook de pagos con validación de firma e idempotencia.
- [ ] KPIs del admin: % de recaudo, listado de morosos y cartera por edad.
- [ ] Pruebas unitarias: la suma exacta del presupuesto, la imputación y las transiciones de estado.

### Fase 5 — Zonas comunes, comunicados y PQRS

- [ ] Configuración de zonas comunes y calendario de reservas.
- [ ] Validación en servidor de horario, cruces y bloqueo por mora. Aprobación o rechazo por el admin.
- [ ] Muro de comunicados con anuncios fijados y adjuntos.
- [ ] PQRS con radicado consecutivo, evidencia, hilo de mensajes, respuesta oficial y flujo de estados.
- [ ] KPIs restantes del dashboard (PQRS abiertas, accesos del día).
- [ ] Pruebas E2E (Playwright) de los criterios de aceptación.

---

## 9. Criterios de aceptación (Definition of Done)

- [ ] Un usuario `RESIDENT` de la Torre 1 Apto 101 **no puede** ver ni consultar por API datos de la Torre 1 Apto 102 ni de otro conjunto.
- [ ] El cálculo masivo de cuentas de cobro distribuye el presupuesto **exactamente** según el coeficiente de cada unidad, sin errores de redondeo (la suma de las cuotas es igual al presupuesto).
- [ ] Una unidad con cartera vencida es bloqueada automáticamente al intentar reservar una zona con `bloquear_si_en_mora = true`.
- [ ] Un guarda registra la llegada de un domicilio en **3 clics o menos** desde la pantalla principal de portería.
- [ ] Aprobar un pago actualiza `saldo_pendiente`, el estado de la cuenta y `estado_cartera` en una sola transacción.
- [ ] Ningún usuario accede a datos sin haber aceptado la política de Habeas Data.
- [ ] El frontend compila sin errores (`ng build`, TypeScript strict) y el backend pasa `ruff`, `mypy` y `pytest`.
- [ ] `python -m scripts.seed` deja una demo funcional para presentaciones comerciales.

---

## 10. Ajustes al requerimiento original

Al revisar la especificación aparecieron vacíos e inconsistencias. Este README ya incorpora los ajustes:

| # | Hallazgo | Ajuste propuesto |
|---|---|---|
| 1 | Stack original: Next.js + Prisma | **Angular** (frontend) + **FastAPI** (backend), con SQLAlchemy, Alembic y Pydantic, y un cliente TypeScript generado desde OpenAPI en lugar de Zod compartido |
| 2 | `SUPER_ADMIN` no existe en el enum de `Membership.rol`, que siempre exige un conjunto | Bandera `User.es_super_admin` (rol de plataforma) |
| 3 | `CuentaCobro` no tiene relación con `ConceptoCobro`, aunque puede haber varios conceptos por periodo | Nueva tabla `CuentaCobroItem` |
| 4 | Las reglas hablan de "unidades activas", pero `Unidad` no tiene campo `activa` | Agregar `Unidad.activa` |
| 5 | La imputación descuenta "de la más antigua" sin distinguir interés y capital | Abonar primero a intereses y luego a capital (Art. 1653 C.C.), con trazabilidad en `AplicacionPago` |
| 6 | Un pago puede cubrir varias cuentas o dejar excedente | `AplicacionPago` (N:M) y saldo a favor |
| 7 | La tasa de mora no tiene tope | Validar contra el máximo legal (Art. 30 Ley 675) |
| 8 | El radicado de PQRS puede colisionar si se generan dos a la vez | Tabla `Consecutivo` con bloqueo de fila |
| 9 | El registro por invitación no tiene modelo de datos | Nueva tabla `Invitacion` |
| 10 | El webhook de pagos no tiene idempotencia | `Pago.id_externo` único y `proveedor_externo` |
| 11 | No hay trazabilidad de acciones financieras | `AuditLog` |
| 12 | El redondeo de cuotas no está definido | Método del mayor residuo sobre pesos enteros |
| 13 | No hay ruta de documentos para el residente, ni gestión de vehículos y mascotas en las fases | Se agregan rutas y tareas en las fases 2 y 5 |
| 14 | `CuentaCobro` puede duplicarse si el cron corre dos veces | Restricción única `(unidad_id, periodo)` |

---

## 11. Decisiones pendientes

1. **Librería de componentes:** ¿Angular Material + Tailwind (recomendado por estabilidad y accesibilidad), PrimeNG (más componentes listos, como calendario y tablas avanzadas) o spartan/ui (estilo shadcn)?
2. **Proveedor de base de datos y hosting:** ¿Supabase o Neon + S3? ¿Dónde se despliegan el backend (Railway, Render, Fly.io, Cloud Run) y el frontend (Vercel, Netlify, Cloudflare Pages)?
3. **"Visitante recurrente" con login:** la especificación pide Habeas Data para visitantes recurrentes, pero no define un rol para ellos. ¿Se excluye del MVP?
4. **Tasa de mora:** ¿la administra el admin manualmente o se automatiza la consulta del tope legal vigente?
5. **Suscripciones SaaS:** ¿el MVP incluye planes y cobro a los conjuntos, o solo la creación de conjuntos por el Super Admin?
6. **PDF de la cuenta de cobro:** ¿basta con una vista imprimible en Angular o se requiere un PDF generado en el backend (WeasyPrint)?
7. **Lector de QR en portería:** ¿cámara de la tablet (web) o lector físico tipo teclado?
8. **Programador de tareas:** ¿cron del proveedor de hosting, GitHub Actions u otro servicio para invocar los endpoints `/cron/*`?

---

## 12. Convenciones de desarrollo

- **Idioma:** dominio y modelos en español (como en la especificación). Código de infraestructura en inglés cuando sea estándar.
- **Nombres:** `snake_case` en Python y base de datos, `camelCase` en TypeScript. Los esquemas Pydantic exponen el JSON en `camelCase` (`alias_generator`) para que el cliente generado sea idiomático en Angular.
- **Ramas:** `main` estable y ramas `feat/<modulo>-<descripcion>`, una por fase o funcionalidad.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `chore:`…).
- **Comandos previstos:**
  - Backend: `uv run fastapi dev`, `uv run pytest`, `uv run ruff check`, `uv run mypy app`, `uv run alembic upgrade head`, `uv run python -m scripts.seed`.
  - Frontend: `npm start`, `npm run build`, `npm test`, `npm run e2e`, `npm run lint`, `npm run api:generate`.
- **Variables de entorno** (`backend/.env.example`): `DATABASE_URL`, `JWT_SECRET`, `JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`, `CORS_ORIGINS`, `RESEND_API_KEY`, `STORAGE_*`, `PAYMENTS_WEBHOOK_SECRET`, `CRON_SECRET`.
- **Frontend** (`frontend/src/environments/`): `apiUrl`.

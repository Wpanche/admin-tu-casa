# tuCasa — Administración de Propiedad Horizontal (Colombia)

> **Estado:** planeación. Este repositorio aún no contiene código; este documento es la hoja de ruta del MVP.

tuCasa es una plataforma SaaS **multi-tenant** para la gestión operativa, financiera y comunitaria de conjuntos residenciales y edificios sometidos al régimen de Propiedad Horizontal en Colombia.

- **Ley 675 de 2001** — Régimen de Propiedad Horizontal (coeficientes, expensas, asamblea).
- **Ley 1581 de 2012** — Protección de Datos Personales (Habeas Data).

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
| **Multi-tenant estricto** | Una sola base de datos PostgreSQL con aislamiento lógico por `conjuntoId`. Ninguna consulta transaccional se ejecuta sin ese filtro. |
| **Mobile-first para portería y residentes** | Tablets en portería con botones grandes, y la experiencia de residentes pensada primero para el celular. |
| **Desktop-first para administración** | Tablas, filtros, importación masiva y conciliación pensadas para pantalla grande. |
| **Baja fricción en portería** | Registrar una visita o un domicilio debe tomar **menos de 15 segundos** y **3 clics o menos** desde la pantalla principal. |
| **Cumplimiento legal por diseño** | Coeficientes, mora, imputación de pagos y Habeas Data están en la lógica de negocio, no solo en la interfaz. |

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

| Capa | Tecnología | Notas |
|---|---|---|
| Framework | **Next.js** (App Router, última versión estable) + **TypeScript** en modo `strict` | Server Components y Server Actions para mutaciones |
| UI | **Tailwind CSS** + **shadcn/ui** + **Lucide Icons** | |
| Base de datos | **PostgreSQL** (Supabase o Neon) | Zona horaria de negocio: `America/Bogota` |
| ORM | **Prisma** | Se elige Prisma sobre Drizzle por la madurez de sus migraciones y del seed |
| Autenticación | **Auth.js** (credenciales + JWT) | Ver [decisiones pendientes](#11-decisiones-pendientes) |
| Validación | **Zod** | Esquemas compartidos entre cliente y servidor |
| Archivos | **Supabase Storage / S3** | Buckets privados y URLs firmadas: comprobantes, fotos de paquetes y minuta, PDFs |
| QR | `qrcode.react` (generación) y lector por cámara en portería | |
| Email | **Resend** | Detrás de `NotificationService` |
| WhatsApp / Push | Interfaz abstracta en `NotificationService` | Lista para Twilio o WhatsApp Cloud API |
| Pagos | Carga manual de comprobante + webhook desacoplado | Lista para Wompi o ePayco (PSE, Nequi, Daviplata) |
| Pruebas | **Vitest** (unitarias y de servicios) + **Playwright** (flujos críticos E2E) | |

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
| Documentos PH | CRUD | — | Lectura (si `visibleParaResidentes`) |

### Estrategia de aislamiento

1. **Capa de aplicación (obligatoria):** helper `requireMembership(conjuntoId, roles[])` en cada Server Action y Route Handler, más una extensión del cliente Prisma que inyecta `conjuntoId` en todas las consultas de modelos *tenant-scoped*.
2. **Filtro por unidad para RESIDENT:** toda consulta de residente filtra además por las `unidadId` de sus membresías activas.
3. **Defensa en profundidad (opcional en el MVP):** políticas RLS de PostgreSQL con `set_config('app.conjunto_id', …)` por transacción.

---

## 5. Modelo de datos

Se implementa en `prisma/schema.prisma`. Todas las tablas transaccionales llevan `conjuntoId` con índice. Montos en `Decimal(14,2)` (pesos colombianos), coeficientes en `Decimal(7,4)` y todos los `id` en UUID o cuid.

### 5.1 Núcleo multi-tenant y copropiedad

| Entidad | Campos clave |
|---|---|
| **Conjunto** | `nombre`, `nit`, `direccion`, `ciudad`, `telefono`, `tasaInteresMoraMensual`, `diaLimitePago`, `logoUrl`, `activo` |
| **Unidad** | `conjuntoId`, `torreBloque`, `numero`, `tipo` (APARTAMENTO, CASA, LOCAL, PARQUEADERO), `coeficiente`, `estadoCartera` (AL_DIA, EN_MORA), `activa`. Única por `(conjuntoId, torreBloque, numero)` |
| **User** | `email` (único), `telefono`, `nombreCompleto`, `documentoIdentidad`, `passwordHash`, `aceptoHabeasData`, `fechaHabeasData`, `esSuperAdmin` |
| **Membership** | `userId`, `conjuntoId`, `unidadId?`, `rol` (ADMIN, GUARD, RESIDENT), `tipoResidente?` (PROPIETARIO, ARRENDATARIO, FAMILIAR), `activo` |
| **Invitacion** | `conjuntoId`, `email`, `rol`, `unidadId?`, `token` (único), `expiraEn`, `usadaEn?`. Alimenta `/register-invite/[token]` |
| **Vehiculo** | `conjuntoId`, `unidadId`, `placa`, `tipo` (CARRO, MOTO, BICICLETA), `marcaColor` |
| **Mascota** | `conjuntoId`, `unidadId`, `nombre`, `especie`, `raza` |

### 5.2 Portería y control de acceso

| Entidad | Campos clave |
|---|---|
| **AutorizacionVisita** | `unidadId`, `creadoPorId`, `nombreVisitante`, `documentoVisitante`, `placaVehiculo?`, `codigoQr` (UUID único), `fechaInicio`, `fechaFin`, `estado` (PENDIENTE, USADO, EXPIRADO, CANCELADO) |
| **RegistroAcceso** | `unidadId`, `guardaId`, `autorizacionId?`, `tipo` (VISITANTE, DOMICILIO, PROVEEDOR), `nombrePersona`, `documento`, `placa`, `observaciones`, `horaEntrada`, `horaSalida?` |
| **Correspondencia** | `unidadId`, `guardaId`, `tipo` (PAQUETE, SOBRE, DOMICILIO, RECIBO_PUBLICO), `remitente`, `fotoUrl?`, `estado` (EN_PORTERIA, ENTREGADO), `fechaRecepcion`, `fechaEntrega?`, `recibidoPorNombre?` |
| **MinutaBitacora** | `guardaId`, `categoria` (NOVEDAD, RONDA, INCIDENTE, ENTREGA_TURNO), `descripcion`, `fotoUrl?` |

### 5.3 Cartera y recaudo

| Entidad | Campos clave |
|---|---|
| **ConceptoCobro** | `nombre`, `calculoPorCoeficiente`, `valorBase` (presupuesto mensual si es por coeficiente, valor fijo si no), `activo` |
| **CuentaCobro** | `unidadId`, `periodo` (`YYYY-MM`), `fechaEmision`, `fechaVencimiento`, `valorCapital`, `valorInteresMora`, `valorTotal`, `saldoPendiente`, `estado` (PENDIENTE, PAGO_PARCIAL, PAGADA, VENCIDA). Única por `(unidadId, periodo)` |
| **CuentaCobroItem** | `cuentaCobroId`, `conceptoCobroId`, `descripcion`, `valor`. Desglose por concepto |
| **Pago** | `unidadId`, `cuentaCobroId?`, `registradoPorId`, `monto`, `metodo` (PSE, NEQUI, DAVIPLATA, TRANSFERENCIA, EFECTIVO), `referencia`, `comprobanteUrl?`, `estado` (EN_REVISION, APROBADO, RECHAZADO), `observacionAdmin?`, `fechaPago`, `proveedorExterno?`, `idExterno?` (único, para que el webhook sea idempotente) |
| **AplicacionPago** | `pagoId`, `cuentaCobroId`, `montoInteres`, `montoCapital`. Traza cómo se imputó cada pago |

### 5.4 Comunicación y PQRS

| Entidad | Campos clave |
|---|---|
| **Comunicado** | `autorId`, `titulo`, `contenido` (Markdown), `categoria` (GENERAL, MANTENIMIENTO, SEGURIDAD, ASAMBLEA), `adjuntoUrl?`, `fijado` |
| **Pqrs** | `unidadId`, `creadoPorId`, `radicado` (ej. `PQRS-2026-0042`, único por conjunto), `tipo` (PETICION, QUEJA, RECLAMO, SUGERENCIA), `asunto`, `descripcion`, `evidenciaUrl?`, `estado` (ABIERTO, EN_PROCESO, RESUELTO, CERRADO) |
| **PqrsMensaje** | `pqrsId`, `autorId`, `mensaje`, `esRespuestaOficial` |
| **Consecutivo** | `conjuntoId`, `tipo`, `anio`, `ultimo`. Genera radicados sin colisiones bajo concurrencia |

### 5.5 Zonas comunes

| Entidad | Campos clave |
|---|---|
| **ZonaComun** | `nombre`, `descripcion`, `capacidad`, `valorAlquiler`, `requiereAprobacion`, `bloquearSiEnMora`, `horarioApertura`, `horarioCierre`, `activa` |
| **ReservaZona** | `zonaComunId`, `unidadId`, `solicitanteId`, `fechaReserva`, `horaInicio`, `horaFin`, `estado` (PENDIENTE_PAGO, CONFIRMADA, RECHAZADA, CANCELADA), `aceptoReglamento` |

### 5.6 Documentos y auditoría

| Entidad | Campos clave |
|---|---|
| **DocumentoPH** | `titulo`, `categoria` (REGLAMENTO_PH, MANUAL_CONVIVENCIA, ACTA_ASAMBLEA, ESTADOS_FINANCIEROS), `archivoUrl`, `visibleParaResidentes` |
| **AuditLog** | `conjuntoId`, `userId`, `accion`, `entidad`, `entidadId`, `datos` (JSON). Registra la aprobación y el rechazo de pagos, los cambios de coeficientes y la generación de cartera |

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

### 6.1 Expensas comunes por coeficiente (Art. 25, Ley 675)

- Si el concepto es por coeficiente: `valorUnidad = valorBase × (coeficiente / 100)`.
- **Redondeo sin pérdidas:** se redondea a pesos enteros con el *método del mayor residuo*. La suma de las cuotas debe ser **exactamente** igual al presupuesto.
- **Validación:** la suma de coeficientes de las unidades activas debe ser `100.0000`. Si no lo es, el panel del admin muestra una alerta con el desfase y se bloquea la generación de cartera por coeficiente hasta corregirlo (con opción de forzarla, que queda registrada en `AuditLog`).

### 6.2 Facturación mensual

- La acción **"Generar facturación del mes"** (manual o por cron en `/api/cron/generar-cartera`) crea una `CuentaCobro` por unidad activa con un `CuentaCobroItem` por concepto activo.
- **Idempotente:** la restricción única `(unidadId, periodo)` impide duplicar cuentas.
- `fechaVencimiento` se calcula a partir de `Conjunto.diaLimitePago`.

### 6.3 Mora e intereses

- Una unidad pasa a `EN_MORA` si tiene al menos una `CuentaCobro` con `fechaVencimiento < hoy` y `saldoPendiente > 0`. En caso contrario queda `AL_DIA`.
- El `estadoCartera` se recalcula al aprobar pagos, al generar facturación y en un cron diario.
- El interés de mora se calcula sobre el **capital vencido**, sin cobrar intereses sobre intereses, con `Conjunto.tasaInteresMoraMensual`. La tasa configurada no puede superar el tope legal (Art. 30 Ley 675: 1,5 veces el interés bancario corriente, sin exceder la usura). Por eso hay que validar la tasa al configurarla.

### 6.4 Pagos e imputación

1. Un comprobante subido por el residente crea un `Pago` en `EN_REVISION`. **No descuenta saldo.**
2. Cuando el ADMIN lo **aprueba**, en una sola transacción atómica:
   - se imputa el monto a las cuentas con saldo, **de la más antigua a la más reciente**;
   - dentro de cada cuenta se abona **primero a intereses y luego a capital** (Art. 1653 del Código Civil);
   - se registran filas en `AplicacionPago` y se actualizan `saldoPendiente` y el `estado` de cada cuenta;
   - un excedente queda como **saldo a favor** de la unidad;
   - se recalcula `Unidad.estadoCartera` y se escribe en `AuditLog`.
3. Si lo **rechaza**, `observacionAdmin` es obligatoria y se notifica al residente.
4. El webhook de pasarela (`/api/webhooks/pagos`) valida la firma, es idempotente por `idExterno` y crea pagos ya `APROBADO`, que pasan por la misma rutina de imputación.

### 6.5 Zonas comunes

- Si `ZonaComun.bloquearSiEnMora` es verdadero y la unidad está `EN_MORA`, el **backend** rechaza la reserva con un mensaje claro ("Tu unidad presenta saldo vencido; ponte al día para reservar").
- La reserva se valida en el servidor: no puede cruzarse con otras reservas activas de la misma zona, debe caer dentro del horario de la zona y requiere `aceptoReglamento`.
- Si `requiereAprobacion` o `valorAlquiler > 0`, la reserva nace en `PENDIENTE_PAGO`. En caso contrario nace `CONFIRMADA`.

### 6.6 Portería

- Al validar un QR se comprueba que exista, que pertenezca al conjunto del guarda, que esté `PENDIENTE` y que la hora actual esté dentro de `[fechaInicio, fechaFin]`. Si todo cuadra, pasa a `USADO` y se crea `RegistroAcceso` en la misma transacción.
- Las autorizaciones vencidas pasan a `EXPIRADO` (cron, o al consultarlas).
- Registrar correspondencia dispara `NotificationService.notifyPackageArrival()`.

### 6.7 Habeas Data y privacidad (Ley 1581 de 2012)

- En el primer inicio de sesión, el dashboard queda bloqueado hasta que el usuario acepte explícitamente la política de tratamiento de datos. Se guardan `aceptoHabeasData` y `fechaHabeasData` (y la versión de la política).
- El **GUARD** nunca ve teléfonos completos (se enmascaran, ej. `300 *** **45`) ni saldos. Solo ve los nombres autorizados y un botón **"Notificar vía App/WhatsApp"**, que se ejecuta en el servidor.
- Los archivos (comprobantes, evidencias) se sirven solo con URLs firmadas de corta duración.

---

## 7. Arquitectura y estructura del proyecto

```
src/
├── app/
│   ├── (auth)/
│   │   ├── login/page.tsx
│   │   ├── habeas-data/page.tsx            # Consentimiento obligatorio
│   │   └── register-invite/[token]/page.tsx
│   ├── (dashboard)/
│   │   ├── layout.tsx                      # Sidebar según rol + selector de conjunto
│   │   ├── page.tsx                        # Redirección según rol
│   │   ├── admin/
│   │   │   ├── page.tsx                    # KPIs: % recaudo, morosos, PQRS abiertas, accesos hoy
│   │   │   ├── unidades/page.tsx           # Torres, unidades, coeficientes, residentes, importación CSV
│   │   │   ├── cartera/page.tsx            # Generación masiva y conciliación de pagos
│   │   │   ├── comunicados/page.tsx        # Circulares
│   │   │   ├── documentos/page.tsx         # Repositorio documental
│   │   │   ├── zonas-comunes/page.tsx      # Configuración y aprobación de reservas
│   │   │   └── pqrs/page.tsx               # Bandeja de tickets
│   │   ├── porteria/
│   │   │   ├── page.tsx                    # Escanear QR / registrar visita / paquetes
│   │   │   ├── correspondencia/page.tsx
│   │   │   └── minuta/page.tsx
│   │   └── residente/
│   │       ├── page.tsx                    # Estado de cuenta, paquetes, avisos
│   │       ├── accesos/page.tsx            # QR de invitados + historial
│   │       ├── pagos/page.tsx              # Cuentas de cobro + comprobantes
│   │       ├── reservas/page.tsx           # Calendario de zonas comunes
│   │       ├── documentos/page.tsx
│   │       └── pqrs/page.tsx
│   └── api/
│       ├── webhooks/pagos/route.ts         # Wompi / ePayco (stub)
│       └── cron/
│           ├── generar-cartera/route.ts
│           └── recalcular-mora/route.ts
├── components/                             # UI compartida (shadcn/ui + componentes propios)
├── lib/
│   ├── db.ts                               # Prisma singleton + extensión multi-tenant
│   ├── auth.ts                             # Sesión, membresía activa y rol
│   ├── permissions.ts                      # requireMembership / guards por rol
│   ├── money.ts                            # Decimal, redondeo y mayor residuo
│   ├── services/
│   │   ├── cartera.service.ts              # Coeficientes, facturación, mora, imputación
│   │   ├── porteria.service.ts             # Tokens QR, accesos, correspondencia
│   │   ├── reservas.service.ts             # Disponibilidad y bloqueo por mora
│   │   ├── pqrs.service.ts                 # Radicados y flujo de estados
│   │   ├── storage.service.ts              # Subida y URLs firmadas
│   │   └── notifications.service.ts        # Email / WhatsApp / Push
│   └── validators/                         # Esquemas Zod por módulo
prisma/
├── schema.prisma
└── seed.ts                                 # "Conjunto Residencial Los Arrayanes"
tests/
├── unit/                                   # Servicios: cartera, reservas, porteria
└── e2e/                                    # Playwright: flujos críticos y aislamiento
```

**Patrones:**

- La lógica de negocio vive en `lib/services`. Las Server Actions y Route Handlers solo validan (Zod), autorizan (`requireMembership`) y delegan.
- Toda mutación financiera se hace en `prisma.$transaction`.
- El conjunto activo se guarda en la sesión o en una cookie y **siempre se revalida** contra las membresías del usuario.

---

## 8. Plan de construcción por fases

Cada fase cierra con `npm run build`, `tsc --noEmit`, lint y las pruebas de la fase en verde.

### Fase 1 — Cimientos, base de datos y multi-tenancy

- [ ] Inicializar Next.js + TypeScript strict + Tailwind + shadcn/ui + Prisma + ESLint/Prettier + Vitest.
- [ ] `prisma/schema.prisma` completo (sección 5) con índices y restricciones únicas.
- [ ] `lib/db.ts` con la extensión multi-tenant, y `lib/permissions.ts`.
- [ ] Autenticación (login, sesión, selector de conjunto) y middleware de protección por rol.
- [ ] Pantalla de consentimiento de Habeas Data que bloquea el dashboard.
- [ ] Layout del dashboard con sidebar según rol y redirección inteligente.
- [ ] `prisma/seed.ts`: "Conjunto Residencial Los Arrayanes" con 2 torres, 20 apartamentos con coeficientes que suman 100 %, 1 admin, 1 guarda y 3 residentes (al día, en mora y con pago en revisión).
- [ ] Prueba de aislamiento: un residente no accede a datos de otra unidad ni de otro conjunto.

### Fase 2 — Censo y administración de unidades

- [ ] CRUD de torres y unidades, edición de coeficientes.
- [ ] Indicador visual de la suma de coeficientes (100 %) con alerta de desfase.
- [ ] Importación de unidades por CSV con vista previa y validación fila a fila.
- [ ] Invitaciones por email para asignar propietarios, arrendatarios, familiares y guardas.
- [ ] Gestión de vehículos y mascotas por unidad.
- [ ] Repositorio documental (`DocumentoPH`) con subida de PDFs y visibilidad para residentes.

### Fase 3 — Portería y control de acceso (prioridad operativa)

- [ ] Residente: crear `AutorizacionVisita`, ver el QR (`qrcode.react`), compartirlo por WhatsApp y consultar el historial.
- [ ] Portería (optimizada para tablet):
  - [ ] Buscador instantáneo por torre y apartamento o por placa.
  - [ ] Escaneo y validación de QR, que crea `RegistroAcceso`.
  - [ ] Registro manual de visita, domicilio o proveedor, y marcación de salida.
  - [ ] Registro rápido de paquetes y domicilios (3 clics o menos) con foto opcional y notificación.
  - [ ] Inventario de correspondencia pendiente y entrega.
  - [ ] Minuta digital con filtros por fecha y categoría.
- [ ] `NotificationService` con Resend y un stub de WhatsApp.
- [ ] Enmascaramiento de datos sensibles para el rol GUARD.

### Fase 4 — Cartera y recaudo

- [ ] Configuración de conceptos de cobro, tasa de mora (con validación del tope) y día límite.
- [ ] `cartera.service.ts`: facturación mensual idempotente, distribución por mayor residuo e intereses de mora.
- [ ] Cron de generación de cartera y de recálculo diario de mora.
- [ ] Residente: listado y detalle de cuentas de cobro (HTML imprimible o PDF) y subida de comprobante.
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
- [ ] Pruebas E2E de los criterios de aceptación.

---

## 9. Criterios de aceptación (Definition of Done)

- [ ] Un usuario `RESIDENT` de la Torre 1 Apto 101 **no puede** ver ni consultar por API datos de la Torre 1 Apto 102 ni de otro conjunto.
- [ ] El cálculo masivo de cuentas de cobro distribuye el presupuesto **exactamente** según el coeficiente de cada unidad, sin errores de redondeo (la suma de las cuotas es igual al presupuesto).
- [ ] Una unidad con cartera vencida es bloqueada automáticamente al intentar reservar una zona con `bloquearSiEnMora = true`.
- [ ] Un guarda registra la llegada de un domicilio en **3 clics o menos** desde la pantalla principal de portería.
- [ ] Aprobar un pago actualiza `saldoPendiente`, el estado de la cuenta y `estadoCartera` en una sola transacción.
- [ ] Ningún usuario accede al dashboard sin haber aceptado la política de Habeas Data.
- [ ] El proyecto compila sin errores (`tsc --noEmit`, `npm run build`) y `npm run db:seed` deja una demo funcional.

---

## 10. Ajustes al requerimiento original

Al revisar la especificación aparecieron vacíos e inconsistencias. Este README ya incorpora los ajustes:

| # | Hallazgo | Ajuste propuesto |
|---|---|---|
| 1 | `SUPER_ADMIN` no existe en el enum de `Membership.rol`, que siempre exige un conjunto | Bandera `User.esSuperAdmin` (rol de plataforma) |
| 2 | `CuentaCobro` no tiene relación con `ConceptoCobro`, aunque puede haber varios conceptos por periodo | Nueva tabla `CuentaCobroItem` |
| 3 | Las reglas hablan de "unidades activas", pero `Unidad` no tiene campo `activa` | Agregar `Unidad.activa` |
| 4 | La imputación descuenta "de la más antigua" sin distinguir interés y capital | Abonar primero a intereses y luego a capital (Art. 1653 C.C.), con trazabilidad en `AplicacionPago` |
| 5 | Un pago puede cubrir varias cuentas o dejar excedente | `AplicacionPago` (N:M) y saldo a favor |
| 6 | La tasa de mora no tiene tope | Validar contra el máximo legal (Art. 30 Ley 675) |
| 7 | El radicado de PQRS puede colisionar si se generan dos a la vez | Tabla `Consecutivo` con bloqueo de fila |
| 8 | La ruta `/register-invite/[token]` no tiene modelo de datos | Nueva tabla `Invitacion` |
| 9 | El webhook de pagos no tiene idempotencia | `Pago.idExterno` único y `proveedorExterno` |
| 10 | No hay trazabilidad de acciones financieras | `AuditLog` |
| 11 | El redondeo de cuotas no está definido | Método del mayor residuo sobre pesos enteros |
| 12 | No hay ruta de documentos para el residente, ni gestión de vehículos y mascotas en las fases | Se agregan rutas y tareas en las fases 2 y 5 |
| 13 | `CuentaCobro` puede duplicarse si el cron corre dos veces | Restricción única `(unidadId, periodo)` |

---

## 11. Decisiones pendientes

1. **Autenticación:** ¿Auth.js con credenciales propias (recomendado, encaja con Prisma) o Supabase Auth?
2. **Proveedor de base de datos y hosting:** ¿Supabase (BD + Storage + Auth en un solo lugar) o Neon + S3? ¿Vercel para el despliegue?
3. **"Visitante recurrente" con login:** la especificación pide Habeas Data para visitantes recurrentes, pero no define un rol para ellos. ¿Se excluye del MVP?
4. **Tasa de mora:** ¿la administra el admin manualmente cada mes o se automatiza la consulta del tope legal vigente?
5. **Suscripciones SaaS:** ¿el MVP incluye planes y cobro a los conjuntos, o solo la creación de conjuntos por el Super Admin?
6. **PDF de la cuenta de cobro:** ¿basta con HTML imprimible o se requiere un PDF generado en el servidor?
7. **Lector de QR en portería:** ¿cámara de la tablet (web) o lector físico tipo teclado?

---

## 12. Convenciones de desarrollo

- **Idioma:** dominio y modelos en español (como en la especificación). Código de infraestructura en inglés cuando sea estándar (`db.ts`, `auth.ts`).
- **Ramas:** `main` estable y ramas `feat/<modulo>-<descripcion>`, una por fase o funcionalidad.
- **Commits:** Conventional Commits (`feat:`, `fix:`, `chore:`…).
- **Scripts previstos:** `dev`, `build`, `lint`, `typecheck`, `test`, `test:e2e`, `db:migrate`, `db:seed`.
- **Variables de entorno** (`.env.example`): `DATABASE_URL`, `AUTH_SECRET`, `RESEND_API_KEY`, `STORAGE_*`, `PAYMENTS_WEBHOOK_SECRET`, `CRON_SECRET`.

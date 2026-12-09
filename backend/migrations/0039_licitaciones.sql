-- Vitrina B: registro público de proveedores y licitaciones con propuestas selladas.
--
-- El proveedor se registra desde la página pública del conjunto; la administración revisa y
-- aprueba. Las licitaciones reciben propuestas por invitación (enlace sin cuenta, solo se
-- guarda el hash del token) y nadie ve valores ni archivos antes del cierre. Con menos
-- propuestas que el mínimo, una adjudicación desde el umbral exige la justificación aprobada
-- por el consejo. El resultado queda público.

-- -- Parámetros (sección EGRESOS, con aprobación del consejo) -----------------------------

ALTER TABLE configuracion_egresos
    ADD COLUMN licitacion_min_propuestas integer NOT NULL DEFAULT 3
        CHECK (licitacion_min_propuestas BETWEEN 1 AND 10),
    ADD COLUMN umbral_licitacion bigint NOT NULL DEFAULT 5000000
        CHECK (umbral_licitacion > 0);
-- Por defecto el umbral de la licitación es el mismo de la unanimidad del consejo.
UPDATE configuracion_egresos SET umbral_licitacion = umbral_unanimidad;

-- -- Registro de proveedores -----------------------------------------------------------------

CREATE TABLE registros_proveedor (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    nombre             text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 2 AND 150),
    nit                text NOT NULL CHECK (nit ~ '^[0-9]{5,15}(-[0-9])?$'),
    contacto_nombre    text NOT NULL CHECK (length(btrim(contacto_nombre)) BETWEEN 3 AND 120),
    correo             text NOT NULL CHECK (correo ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'
                                            AND length(correo) <= 254),
    telefono           text NOT NULL CHECK (length(telefono) BETWEEN 7 AND 20),
    servicios          text NOT NULL CHECK (length(btrim(servicios)) BETWEEN 10 AND 1000),
    rut_archivo_id     uuid NOT NULL,
    camara_archivo_id  uuid,
    -- Autorización del tratamiento de los datos de contacto (Ley 1581 de 2012).
    autorizado_en      timestamptz NOT NULL,
    recibido_en        timestamptz NOT NULL,
    estado             text NOT NULL DEFAULT 'PENDIENTE'
                           CHECK (estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO')),
    proveedor_id       uuid,
    motivo_rechazo     text CHECK (motivo_rechazo IS NULL
                                   OR length(btrim(motivo_rechazo)) BETWEEN 5 AND 1000),
    resuelto_por_id    uuid REFERENCES usuarios (id),
    resuelto_en        timestamptz,
    FOREIGN KEY (rut_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (camara_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    CHECK ((estado = 'APROBADO') = (proveedor_id IS NOT NULL)),
    CHECK ((estado = 'RECHAZADO') = (motivo_rechazo IS NOT NULL)),
    CHECK ((estado = 'PENDIENTE') = (resuelto_en IS NULL))
);
-- Un mismo NIT no tiene dos registros pendientes en el conjunto.
CREATE UNIQUE INDEX registros_proveedor_pendiente_idx
    ON registros_proveedor (conjunto_id, (split_part(nit, '-', 1)))
    WHERE estado = 'PENDIENTE';
CREATE INDEX registros_proveedor_bandeja_idx
    ON registros_proveedor (conjunto_id, estado, recibido_en DESC);

-- -- Licitaciones ------------------------------------------------------------------------

CREATE TABLE licitaciones (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    titulo                 text NOT NULL CHECK (length(btrim(titulo)) BETWEEN 5 AND 150),
    descripcion            text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 20 AND 4000),
    categoria_id           uuid NOT NULL,
    -- Se muestra en la página pública mientras está abierta y con su resultado.
    publica                boolean NOT NULL DEFAULT true,
    cierra_en              timestamptz NOT NULL,
    estado                 text NOT NULL DEFAULT 'BORRADOR' CHECK (estado IN (
                               'BORRADOR', 'ABIERTA', 'EN_JUSTIFICACION', 'ADJUDICADA',
                               'DESIERTA', 'CANCELADA')),
    abierta_en             timestamptz,
    -- Adjudicación: la propuesta elegida, por qué (si no es la de menor valor) y, con menos
    -- propuestas que el mínimo desde el umbral, la justificación que vota el consejo.
    propuesta_id           uuid,
    motivo_eleccion        text CHECK (motivo_eleccion IS NULL
                                       OR length(btrim(motivo_eleccion)) BETWEEN 10 AND 2000),
    justificacion          text CHECK (justificacion IS NULL
                                       OR length(btrim(justificacion)) BETWEEN 20 AND 2000),
    propuestas_recibidas   integer CHECK (propuestas_recibidas >= 0),
    min_propuestas         integer CHECK (min_propuestas BETWEEN 1 AND 10),
    regla_aprobacion       text CHECK (regla_aprobacion IN ('MAYORIA', 'UNANIMIDAD')),
    aprobadores_requeridos uuid[],
    -- Cada envío de una justificación al consejo es una ronda de votación nueva.
    ronda                  integer NOT NULL DEFAULT 0 CHECK (ronda >= 0),
    -- Motivo de una licitación desierta o cancelada.
    motivo_cierre          text CHECK (motivo_cierre IS NULL
                                       OR length(btrim(motivo_cierre)) BETWEEN 10 AND 2000),
    resuelta_en            timestamptz,
    resuelta_por_id        uuid REFERENCES usuarios (id),
    creada_por_id          uuid NOT NULL REFERENCES usuarios (id),
    creada_en              timestamptz NOT NULL,
    actualizada_en         timestamptz NOT NULL,
    UNIQUE (id, conjunto_id),
    FOREIGN KEY (categoria_id, conjunto_id) REFERENCES categorias_egreso (id, conjunto_id),
    CHECK ((estado = 'BORRADOR') = (abierta_en IS NULL)),
    CHECK ((estado IN ('EN_JUSTIFICACION', 'ADJUDICADA')) = (propuesta_id IS NOT NULL)),
    CHECK ((estado = 'EN_JUSTIFICACION') <= (justificacion IS NOT NULL
                                             AND regla_aprobacion IS NOT NULL)),
    CHECK ((estado IN ('DESIERTA', 'CANCELADA')) = (motivo_cierre IS NOT NULL))
);
CREATE INDEX licitaciones_conjunto_idx ON licitaciones (conjunto_id, creada_en DESC);

CREATE TABLE invitaciones_licitacion (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    licitacion_id  uuid NOT NULL,
    proveedor_id   uuid NOT NULL,
    correo         text NOT NULL CHECK (length(correo) BETWEEN 3 AND 254),
    token_hash     text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    creada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    creada_en      timestamptz NOT NULL,
    UNIQUE (id, conjunto_id),
    UNIQUE (licitacion_id, proveedor_id),
    FOREIGN KEY (licitacion_id, conjunto_id) REFERENCES licitaciones (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id)
);

-- Una propuesta por invitación; el proveedor la reemplaza mientras la licitación está abierta.
CREATE TABLE propuestas_licitacion (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    licitacion_id   uuid NOT NULL,
    invitacion_id   uuid NOT NULL UNIQUE,
    valor           bigint NOT NULL CHECK (valor > 0),
    plazo_dias      integer NOT NULL CHECK (plazo_dias BETWEEN 1 AND 3650),
    descripcion     text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 10 AND 2000),
    archivo_id      uuid NOT NULL,
    versiones       integer NOT NULL DEFAULT 1 CHECK (versiones BETWEEN 1 AND 20),
    enviada_en      timestamptz NOT NULL,
    actualizada_en  timestamptz NOT NULL,
    UNIQUE (id, licitacion_id),
    FOREIGN KEY (licitacion_id, conjunto_id) REFERENCES licitaciones (id, conjunto_id),
    FOREIGN KEY (invitacion_id, conjunto_id) REFERENCES invitaciones_licitacion (id, conjunto_id),
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);

ALTER TABLE licitaciones
    ADD FOREIGN KEY (propuesta_id, id) REFERENCES propuestas_licitacion (id, licitacion_id);

CREATE TABLE votos_licitacion (
    licitacion_id  uuid NOT NULL,
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    ronda          integer NOT NULL CHECK (ronda >= 1),
    consejero_id   uuid NOT NULL REFERENCES usuarios (id),
    decision       text NOT NULL CHECK (decision IN ('APROBAR', 'RECHAZAR')),
    comentario     text CHECK (length(comentario) <= 1000),
    fecha          timestamptz NOT NULL,
    PRIMARY KEY (licitacion_id, ronda, consejero_id),
    FOREIGN KEY (licitacion_id, conjunto_id) REFERENCES licitaciones (id, conjunto_id)
);

-- Núcleo multi-tenant de tuCasa: usuarios, políticas de datos, conjuntos,
-- unidades, membresías, auditoría y consecutivos.

CREATE EXTENSION IF NOT EXISTS citext;

CREATE TABLE usuarios (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cognito_sub         text NOT NULL UNIQUE,
    email               citext NOT NULL UNIQUE,
    nombre_completo     text NOT NULL CHECK (length(btrim(nombre_completo)) > 0),
    telefono            text,
    documento_identidad text,
    activo              boolean NOT NULL DEFAULT true,
    creado_en           timestamptz NOT NULL DEFAULT now(),
    actualizado_en      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE politicas_datos (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    version          text NOT NULL UNIQUE CHECK (length(btrim(version)) > 0),
    texto            text NOT NULL CHECK (length(btrim(texto)) > 0),
    vigente_desde    timestamptz NOT NULL,
    publicada_por_id uuid NOT NULL REFERENCES usuarios (id),
    publicada_en     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX politicas_datos_vigencia_idx ON politicas_datos (vigente_desde DESC);

CREATE TABLE aceptaciones_politica (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid NOT NULL REFERENCES usuarios (id),
    politica_id uuid NOT NULL REFERENCES politicas_datos (id),
    aceptada_en timestamptz NOT NULL DEFAULT now(),
    ip          inet,
    user_agent  text,
    UNIQUE (usuario_id, politica_id)
);

CREATE TABLE conjuntos (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre               text NOT NULL CHECK (length(btrim(nombre)) > 0),
    nit                  text NOT NULL UNIQUE CHECK (nit ~ '^[0-9]{6,12}(-[0-9])?$'),
    direccion            text NOT NULL,
    ciudad               text NOT NULL,
    telefono             text,
    email_administracion citext,
    etapa                text NOT NULL DEFAULT 'CONFIGURACION_INICIAL'
                         CHECK (etapa IN ('CONFIGURACION_INICIAL', 'EN_OPERACION')),
    activo               boolean NOT NULL DEFAULT true,
    creado_por_id        uuid NOT NULL REFERENCES usuarios (id),
    creado_en            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE unidades (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    torre_bloque text NOT NULL DEFAULT '',
    numero       text NOT NULL CHECK (length(btrim(numero)) > 0),
    tipo         text NOT NULL CHECK (tipo IN ('APARTAMENTO', 'CASA', 'LOCAL', 'PARQUEADERO')),
    coeficiente  numeric(7, 4) NOT NULL CHECK (coeficiente > 0 AND coeficiente <= 100),
    activa       boolean NOT NULL DEFAULT true,
    creado_en    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conjunto_id, torre_bloque, numero),
    -- Permite llaves foráneas compuestas que garantizan el mismo conjunto.
    UNIQUE (id, conjunto_id)
);

CREATE TABLE membresias (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id       uuid NOT NULL REFERENCES usuarios (id),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id        uuid,
    rol              text NOT NULL
                     CHECK (rol IN ('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL', 'GUARD', 'RESIDENT')),
    tipo_residente   text CHECK (tipo_residente IN ('PROPIETARIO', 'ARRENDATARIO', 'FAMILIAR')),
    reside_en_unidad boolean NOT NULL DEFAULT false,
    hogar_de_id      uuid REFERENCES membresias (id),
    fecha_inicio     date NOT NULL DEFAULT current_date,
    fecha_fin        date,
    activo           boolean NOT NULL DEFAULT true,
    invitado_por_id  uuid REFERENCES usuarios (id),
    invitado_en      timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (fecha_fin IS NULL OR fecha_fin >= fecha_inicio),
    CHECK ((rol = 'RESIDENT') = (unidad_id IS NOT NULL AND tipo_residente IS NOT NULL)),
    CHECK (tipo_residente <> 'ARRENDATARIO' OR fecha_fin IS NOT NULL),
    CHECK (tipo_residente <> 'FAMILIAR' OR hogar_de_id IS NOT NULL)
);
CREATE UNIQUE INDEX membresias_activa_unica_idx
    ON membresias (usuario_id, conjunto_id, rol, unidad_id) NULLS NOT DISTINCT
    WHERE activo;
CREATE INDEX membresias_conjunto_idx ON membresias (conjunto_id) WHERE activo;
CREATE INDEX membresias_usuario_idx ON membresias (usuario_id) WHERE activo;

CREATE TABLE audit_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id uuid REFERENCES conjuntos (id),
    usuario_id  uuid REFERENCES usuarios (id),
    accion      text NOT NULL,
    entidad     text NOT NULL,
    entidad_id  text,
    datos       jsonb NOT NULL DEFAULT '{}'::jsonb,
    creado_en   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_conjunto_idx ON audit_log (conjunto_id, creado_en DESC);

-- La bitácora de auditoría solo admite inserciones.
CREATE FUNCTION audit_log_solo_insercion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log es de solo inserción';
END;
$$;
CREATE TRIGGER audit_log_inmutable
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_solo_insercion();

CREATE TABLE consecutivos (
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    tipo        text NOT NULL,
    anio        integer NOT NULL,
    ultimo      integer NOT NULL DEFAULT 0 CHECK (ultimo >= 0),
    PRIMARY KEY (conjunto_id, tipo, anio)
);

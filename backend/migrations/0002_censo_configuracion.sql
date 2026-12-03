-- Fase 2: archivos, repositorio documental, actas de nombramiento, vehículos,
-- mascotas, solicitudes de cambio de configuración y cola de correos.

-- Archivo guardado en el almacenamiento de objetos (S3). La base guarda la llave,
-- nunca el contenido.
CREATE TABLE archivos (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    llave          text NOT NULL UNIQUE,
    nombre         text NOT NULL CHECK (length(btrim(nombre)) > 0),
    tipo_contenido text NOT NULL,
    tamano_bytes   bigint NOT NULL CHECK (tamano_bytes > 0),
    hash_sha256    text NOT NULL CHECK (hash_sha256 ~ '^[0-9a-f]{64}$'),
    subido_por_id  uuid NOT NULL REFERENCES usuarios (id),
    subido_en      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);
CREATE INDEX archivos_conjunto_idx ON archivos (conjunto_id);

CREATE TABLE documentos (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id             uuid NOT NULL REFERENCES conjuntos (id),
    titulo                  text NOT NULL CHECK (length(btrim(titulo)) > 0),
    categoria               text NOT NULL CHECK (categoria IN (
                                'REGLAMENTO_PH', 'MANUAL_CONVIVENCIA', 'ACTA_ASAMBLEA',
                                'ESTADOS_FINANCIEROS')),
    archivo_id              uuid NOT NULL,
    visible_para_residentes boolean NOT NULL DEFAULT false,
    activo                  boolean NOT NULL DEFAULT true,
    creado_por_id           uuid NOT NULL REFERENCES usuarios (id),
    creado_en               timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (id, conjunto_id)
);
CREATE INDEX documentos_conjunto_idx ON documentos (conjunto_id) WHERE activo;

-- Consejeros y revisor fiscal se registran con el acta que los nombra; los
-- familiares pueden ver la información financiera si el titular del hogar lo permite.
ALTER TABLE membresias
    ADD COLUMN acta_documento_id uuid,
    ADD COLUMN ve_finanzas boolean NOT NULL DEFAULT false,
    ADD COLUMN terminada_en timestamptz,
    ADD FOREIGN KEY (acta_documento_id, conjunto_id) REFERENCES documentos (id, conjunto_id),
    ADD CHECK (rol NOT IN ('CONSEJO', 'REVISOR_FISCAL') OR acta_documento_id IS NOT NULL);

-- Un solo arriendo activo por unidad.
CREATE UNIQUE INDEX membresias_arriendo_unico_idx
    ON membresias (unidad_id) WHERE activo AND tipo_residente = 'ARRENDATARIO';
CREATE INDEX membresias_hogar_idx ON membresias (hogar_de_id) WHERE activo;
CREATE INDEX membresias_fin_idx ON membresias (fecha_fin) WHERE activo AND fecha_fin IS NOT NULL;

CREATE TABLE vehiculos (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id   uuid NOT NULL,
    placa       text NOT NULL CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    tipo        text NOT NULL CHECK (tipo IN ('CARRO', 'MOTO', 'BICICLETA')),
    marca_color text,
    activo      boolean NOT NULL DEFAULT true,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id)
);
CREATE UNIQUE INDEX vehiculos_placa_idx ON vehiculos (conjunto_id, placa) WHERE activo;
CREATE INDEX vehiculos_unidad_idx ON vehiculos (unidad_id) WHERE activo;

CREATE TABLE mascotas (
    id                        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id               uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id                 uuid NOT NULL,
    nombre                    text NOT NULL CHECK (length(btrim(nombre)) > 0),
    especie                   text NOT NULL CHECK (length(btrim(especie)) > 0),
    raza                      text,
    potencialmente_peligrosa  boolean NOT NULL DEFAULT false,
    vacunas_vigentes_hasta    date,
    carne_vacunas_archivo_id  uuid,
    poliza_archivo_id         uuid,
    poliza_vence              date,
    -- Último vencimiento para el que ya se envió recordatorio (evita repetirlo).
    recordatorio_vacunas_para date,
    recordatorio_poliza_para  date,
    activa                    boolean NOT NULL DEFAULT true,
    creado_en                 timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (carne_vacunas_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (poliza_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX mascotas_unidad_idx ON mascotas (unidad_id) WHERE activa;

-- Cambios de configuración. En la etapa de configuración inicial se registran ya
-- aplicados; en operación esperan la aprobación unánime del consejo.
CREATE TABLE solicitudes_cambio (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    tipo            text NOT NULL CHECK (tipo IN ('DIRECTO', 'APROBACION', 'CONFIGURACION_INICIAL')),
    propuesta_por_id uuid NOT NULL REFERENCES usuarios (id),
    motivo          text NOT NULL CHECK (length(btrim(motivo)) > 0),
    secciones       text[] NOT NULL,
    parametros      text[] NOT NULL,
    cambios         jsonb NOT NULL,
    estado          text NOT NULL CHECK (estado IN (
                        'PENDIENTE', 'APROBADA', 'RECHAZADA', 'CANCELADA', 'VENCIDA')),
    creada_en       timestamptz NOT NULL DEFAULT now(),
    expira_en       timestamptz,
    recordatorio_en timestamptz,
    resuelta_en     timestamptz,
    aplicada_en     timestamptz,
    CHECK (tipo <> 'DIRECTO' OR (estado = 'APROBADA' AND expira_en IS NULL)),
    CHECK (tipo = 'DIRECTO' OR expira_en IS NOT NULL)
);
CREATE INDEX solicitudes_conjunto_idx ON solicitudes_cambio (conjunto_id, creada_en DESC);
CREATE INDEX solicitudes_pendientes_idx ON solicitudes_cambio (expira_en) WHERE estado = 'PENDIENTE';

-- Consejeros que deben votar (fijados al enviar la solicitud).
CREATE TABLE solicitud_aprobadores (
    solicitud_id uuid NOT NULL REFERENCES solicitudes_cambio (id),
    usuario_id   uuid NOT NULL REFERENCES usuarios (id),
    membresia_id uuid NOT NULL REFERENCES membresias (id),
    voto         text CHECK (voto IN ('APROBADA', 'RECHAZADA')),
    comentario   text,
    votado_en    timestamptz,
    PRIMARY KEY (solicitud_id, usuario_id),
    CHECK ((voto IS NULL) = (votado_en IS NULL))
);

-- Cola de correos (patrón outbox): se escribe en la misma transacción que el
-- hecho que lo origina y un despachador lo envía por SES.
CREATE TABLE envios_correo (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid REFERENCES conjuntos (id),
    tipo           text NOT NULL,
    destinatario   citext NOT NULL,
    asunto         text NOT NULL,
    cuerpo         text NOT NULL,
    estado         text NOT NULL DEFAULT 'EN_COLA'
                   CHECK (estado IN ('EN_COLA', 'ENVIADO', 'ENTREGADO', 'REBOTADO', 'QUEJA', 'FALLIDO')),
    intentos       integer NOT NULL DEFAULT 0,
    ses_message_id text,
    ultimo_error   text,
    creado_en      timestamptz NOT NULL DEFAULT now(),
    enviado_en     timestamptz,
    actualizado_en timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX envios_correo_cola_idx ON envios_correo (creado_en) WHERE estado = 'EN_COLA';

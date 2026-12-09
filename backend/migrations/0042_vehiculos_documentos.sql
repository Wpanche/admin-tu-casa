-- Vehículos con documentos y revisión de la administración (README, 6.31).
--
-- La administración define, por tipo de vehículo, qué documentos se piden (por ejemplo, la
-- licencia de tránsito y el SOAT de un carro). Quien vive en la unidad registra el vehículo y
-- sube esos documentos (uno o varios archivos por requisito); la administración lo aprueba o lo
-- rechaza con motivo. Solo los vehículos aprobados participan en el sorteo de parqueaderos.

CREATE TABLE requisitos_vehiculo (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    tipo_vehiculo    text NOT NULL CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    nombre           text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 3 AND 80),
    descripcion      text CHECK (descripcion IS NULL OR length(btrim(descripcion)) BETWEEN 1 AND 300),
    -- El documento tiene fecha de vencimiento (SOAT, revisión técnico-mecánica): se pide al subirlo.
    pide_vencimiento boolean NOT NULL DEFAULT false,
    activo           boolean NOT NULL DEFAULT true,
    creado_por_id    uuid NOT NULL REFERENCES usuarios (id),
    creado_en        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);
CREATE UNIQUE INDEX requisitos_vehiculo_nombre_idx
    ON requisitos_vehiculo (conjunto_id, tipo_vehiculo, lower(btrim(nombre))) WHERE activo;

-- Los vehículos ya registrados quedan por revisar: aún no tienen documentos.
ALTER TABLE vehiculos
    ADD CONSTRAINT vehiculos_id_conjunto_key UNIQUE (id, conjunto_id),
    ADD COLUMN estado text NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO')),
    ADD COLUMN motivo_rechazo text
        CHECK (motivo_rechazo IS NULL OR length(btrim(motivo_rechazo)) BETWEEN 5 AND 500),
    ADD COLUMN revisado_por_id uuid REFERENCES usuarios (id),
    ADD COLUMN revisado_en timestamptz,
    ADD CONSTRAINT vehiculos_revision_check CHECK (
        (estado = 'PENDIENTE') = (revisado_en IS NULL)
        AND (estado = 'RECHAZADO') = (motivo_rechazo IS NOT NULL)
    );
CREATE INDEX vehiculos_pendientes_idx ON vehiculos (conjunto_id) WHERE activo AND estado = 'PENDIENTE';

CREATE TABLE documentos_vehiculo (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id   uuid NOT NULL REFERENCES conjuntos (id),
    vehiculo_id   uuid NOT NULL,
    requisito_id  uuid NOT NULL,
    archivo_id    uuid NOT NULL,
    vence_en      date,
    subido_por_id uuid NOT NULL REFERENCES usuarios (id),
    subido_en     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (vehiculo_id, conjunto_id) REFERENCES vehiculos (id, conjunto_id),
    FOREIGN KEY (requisito_id, conjunto_id) REFERENCES requisitos_vehiculo (id, conjunto_id),
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX documentos_vehiculo_vehiculo_idx ON documentos_vehiculo (vehiculo_id, subido_en);

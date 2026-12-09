-- Unidades en arriendo y en venta (README, 6.30): el propietario publica el anuncio de su unidad
-- y la administración lo aprueba antes de que salga en la página pública del conjunto.

CREATE TABLE anuncios_unidad (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id         uuid NOT NULL,
    tipo              text NOT NULL CHECK (tipo IN ('ARRIENDO', 'VENTA')),
    publicado_por_id  uuid NOT NULL REFERENCES usuarios (id),
    titulo            text NOT NULL CHECK (length(btrim(titulo)) BETWEEN 5 AND 120),
    descripcion       text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 20 AND 2000),
    -- Canon mensual (arriendo) o precio total (venta), en pesos.
    precio            bigint NOT NULL CHECK (precio > 0 AND precio <= 100000000000),
    area_m2           numeric(7, 2) CHECK (area_m2 IS NULL OR area_m2 > 0),
    habitaciones      smallint CHECK (habitaciones IS NULL OR habitaciones BETWEEN 0 AND 20),
    banos             smallint CHECK (banos IS NULL OR banos BETWEEN 0 AND 20),
    parqueaderos      smallint CHECK (parqueaderos IS NULL OR parqueaderos BETWEEN 0 AND 10),
    -- Contacto que el propietario autoriza publicar: al menos teléfono o correo.
    contacto_nombre   text NOT NULL CHECK (length(btrim(contacto_nombre)) BETWEEN 3 AND 120),
    telefono          text CHECK (telefono IS NULL OR length(telefono) BETWEEN 7 AND 20),
    correo            text CHECK (correo IS NULL OR correo ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    estado            text NOT NULL DEFAULT 'PENDIENTE'
                      CHECK (estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'RETIRADO')),
    motivo_rechazo    text CHECK (motivo_rechazo IS NULL OR length(btrim(motivo_rechazo)) BETWEEN 5 AND 1000),
    motivo_retiro     text CHECK (motivo_retiro IS NULL OR length(btrim(motivo_retiro)) BETWEEN 5 AND 1000),
    revisado_por_id   uuid REFERENCES usuarios (id),
    revisado_en       timestamptz,
    vence_en          timestamptz,
    retirado_por_id   uuid REFERENCES usuarios (id),
    retirado_en       timestamptz,
    creado_en         timestamptz NOT NULL,
    actualizado_en    timestamptz NOT NULL,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (telefono IS NOT NULL OR correo IS NOT NULL),
    CHECK (estado <> 'APROBADO' OR (vence_en IS NOT NULL AND revisado_en IS NOT NULL)),
    CHECK (estado <> 'RECHAZADO' OR (motivo_rechazo IS NOT NULL AND revisado_en IS NOT NULL)),
    CHECK (estado <> 'RETIRADO' OR retirado_en IS NOT NULL)
);
-- Un anuncio vigente (por revisar o aprobado) por unidad y tipo.
CREATE UNIQUE INDEX anuncios_unidad_vigente_idx
    ON anuncios_unidad (unidad_id, tipo) WHERE estado IN ('PENDIENTE', 'APROBADO');
CREATE INDEX anuncios_unidad_conjunto_idx ON anuncios_unidad (conjunto_id, estado, creado_en DESC);
CREATE INDEX anuncios_unidad_publicador_idx ON anuncios_unidad (publicado_por_id);

CREATE TABLE anuncio_fotos (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    anuncio_id   uuid NOT NULL REFERENCES anuncios_unidad (id),
    archivo_id   uuid NOT NULL,
    descripcion  text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 1 AND 150),
    orden        integer NOT NULL CHECK (orden >= 0),
    creado_en    timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX anuncio_fotos_anuncio_idx ON anuncio_fotos (anuncio_id, orden);

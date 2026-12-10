-- Cambio del consejo de administración propuesto por la administración del conjunto.
--
-- La asamblea elige el consejo (Ley 675, art. 53) y la administración registra el cambio con el
-- acta: quiénes entran, quiénes salen y hasta cuándo va el periodo. Lo revisa:
-- - tuCasa (PLATAFORMA), si el conjunto no tiene consejo: el primero se valida contra el acta.
-- - el consejo vigente (CONSEJO), en los cambios siguientes: se aprueba con la mayoría de sus
--   miembros, incluidos los que salen. tuCasa puede resolverlo si el consejo no responde.
-- Al aprobarse, los que salen dejan el consejo y los que entran quedan con el acta del cambio.

CREATE TABLE cambios_consejo (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    acta_documento_id uuid NOT NULL,
    fecha_asamblea    date NOT NULL,
    periodo_hasta     date NOT NULL CHECK (periodo_hasta > fecha_asamblea),
    -- Propietarios que entran (usuarios) y consejeros que salen (membresías CONSEJO).
    entrantes         uuid[] NOT NULL DEFAULT '{}',
    salientes         uuid[] NOT NULL DEFAULT '{}',
    revisa            text NOT NULL CHECK (revisa IN ('PLATAFORMA', 'CONSEJO')),
    estado            text NOT NULL DEFAULT 'PENDIENTE'
                      CHECK (estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'CANCELADO')),
    motivo_rechazo    text CHECK (motivo_rechazo IS NULL OR length(btrim(motivo_rechazo)) BETWEEN 3 AND 500),
    propuesto_por_id  uuid NOT NULL REFERENCES usuarios (id),
    propuesto_en      timestamptz NOT NULL,
    resuelto_por_id   uuid REFERENCES usuarios (id),
    resuelto_en       timestamptz,
    -- Aviso a la administración cuando vence el periodo (una sola vez por cambio aprobado).
    vencimiento_avisado_en timestamptz,
    FOREIGN KEY (acta_documento_id, conjunto_id) REFERENCES documentos (id, conjunto_id),
    CHECK (cardinality(entrantes) + cardinality(salientes) > 0),
    CHECK ((estado = 'PENDIENTE') = (resuelto_en IS NULL)),
    CHECK (estado <> 'RECHAZADO' OR motivo_rechazo IS NOT NULL)
);
-- Un solo cambio pendiente por conjunto.
CREATE UNIQUE INDEX cambios_consejo_pendiente_idx
    ON cambios_consejo (conjunto_id) WHERE estado = 'PENDIENTE';
CREATE INDEX cambios_consejo_conjunto_idx ON cambios_consejo (conjunto_id, propuesto_en DESC);

CREATE TABLE votos_cambio_consejo (
    cambio_id  uuid NOT NULL REFERENCES cambios_consejo (id),
    usuario_id uuid NOT NULL REFERENCES usuarios (id),
    voto       text NOT NULL CHECK (voto IN ('APROBADO', 'RECHAZADO')),
    comentario text CHECK (comentario IS NULL OR length(btrim(comentario)) BETWEEN 1 AND 500),
    votado_en  timestamptz NOT NULL,
    PRIMARY KEY (cambio_id, usuario_id),
    CHECK (voto <> 'RECHAZADO' OR comentario IS NOT NULL)
);

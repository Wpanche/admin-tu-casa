-- Política de devolución de reservas y descargos sin consejo habilitado.

-- 1. Tramos de devolución por anticipación de la cancelación (sección ZONAS_COMUNES).
--    Al cancelar una reserva pagada se aplica el tramo con más horas mínimas que la
--    anticipación alcanza. Cada conjunto empieza con un único tramo «desde 0 horas, 100 %»,
--    que reproduce el comportamiento anterior (devolución completa siempre).
CREATE TABLE tramos_devolucion_reserva (
    conjunto_id   uuid NOT NULL REFERENCES configuracion_zonas (conjunto_id),
    horas_minimas integer NOT NULL CHECK (horas_minimas BETWEEN 0 AND 8760),
    porcentaje    integer NOT NULL CHECK (porcentaje BETWEEN 0 AND 100),
    PRIMARY KEY (conjunto_id, horas_minimas)
);
INSERT INTO tramos_devolucion_reserva (conjunto_id, horas_minimas, porcentaje)
SELECT conjunto_id, 0, 100 FROM configuracion_zonas;

CREATE OR REPLACE FUNCTION crear_configuracion_zonas() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_zonas (conjunto_id) VALUES (NEW.id);
    INSERT INTO tramos_devolucion_reserva (conjunto_id, horas_minimas, porcentaje)
    VALUES (NEW.id, 0, 100);
    RETURN NEW;
END;
$$;

-- 2. Devolución de una reserva pagada que se cancela. Queda con el valor, el motivo y el
--    cálculo (tramo, horas de anticipación). SIN_DEVOLUCION deja constancia de un 0 %;
--    PENDIENTE espera a que la administración la pague; PAGADA guarda medio, fecha,
--    referencia y soporte. La exportación contable la registra en la fecha en que se marca
--    pagada (``pagada_en``), no al cancelar.
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_id_conjunto_key UNIQUE (id, conjunto_id);

CREATE TABLE devoluciones_reserva (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    reserva_id         uuid NOT NULL UNIQUE,
    valor_pagado       bigint NOT NULL CHECK (valor_pagado > 0),
    porcentaje         integer NOT NULL CHECK (porcentaje BETWEEN 0 AND 100),
    valor              bigint NOT NULL CHECK (valor >= 0),
    estado             text NOT NULL CHECK (estado IN ('SIN_DEVOLUCION', 'PENDIENTE', 'PAGADA')),
    motivo             text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 1 AND 1000),
    calculo            jsonb NOT NULL,
    creada_por_id      uuid REFERENCES usuarios (id),
    creada_en          timestamptz NOT NULL,
    medio              text CHECK (medio IN (
                           'TRANSFERENCIA', 'CHEQUE', 'EFECTIVO', 'CONSIGNACION',
                           'DEBITO_AUTOMATICO')),
    fecha_pago         date,
    referencia         text CHECK (length(btrim(referencia)) BETWEEN 1 AND 200),
    soporte_archivo_id uuid,
    pagada_por_id      uuid REFERENCES usuarios (id),
    pagada_en          timestamptz,
    -- Devolución registrada por la migración 0026 (sin medio ni referencia).
    migrada            boolean NOT NULL DEFAULT false,
    FOREIGN KEY (reserva_id, conjunto_id) REFERENCES reservas_zona (id, conjunto_id),
    FOREIGN KEY (soporte_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK (valor <= valor_pagado),
    CHECK ((estado = 'SIN_DEVOLUCION') = (valor = 0)),
    CHECK ((estado = 'PAGADA') = (pagada_en IS NOT NULL)),
    CHECK (estado = 'PAGADA' OR (medio IS NULL AND fecha_pago IS NULL AND referencia IS NULL
                                 AND soporte_archivo_id IS NULL AND pagada_por_id IS NULL)),
    CHECK (estado <> 'PAGADA' OR migrada
           OR (medio IS NOT NULL AND fecha_pago IS NOT NULL AND referencia IS NOT NULL
               AND pagada_por_id IS NOT NULL))
);
CREATE INDEX devoluciones_pendientes_idx ON devoluciones_reserva (conjunto_id, creada_en)
    WHERE estado = 'PENDIENTE';
CREATE INDEX devoluciones_pagadas_idx ON devoluciones_reserva (conjunto_id, pagada_en)
    WHERE estado = 'PAGADA';

-- Las devoluciones que registró la 0026 (al cancelar, siempre completas) quedan PAGADAS en la
-- fecha en que se registraron: la exportación contable las sigue poniendo en el mismo mes y
-- ninguna exportación pasada cambia.
INSERT INTO devoluciones_reserva (conjunto_id, reserva_id, valor_pagado, porcentaje, valor,
                                  estado, motivo, calculo, creada_por_id, creada_en,
                                  pagada_por_id, pagada_en, migrada)
SELECT r.conjunto_id, r.id, r.valor,
       round(r.reembolso_valor * 100.0 / r.valor)::integer, r.reembolso_valor, 'PAGADA',
       left(COALESCE(NULLIF(btrim(r.motivo), ''), 'Reserva cancelada'), 1000),
       jsonb_build_object('origen', 'MIGRACION_0026',
                          'nota', 'Devolución completa registrada al cancelar, antes de la '
                                  || 'política de devolución por tramos'),
       r.reembolsada_por_id, r.reembolsada_en, r.reembolsada_por_id, r.reembolsada_en, true
  FROM reservas_zona r
 WHERE r.reembolsada_en IS NOT NULL;

ALTER TABLE reservas_zona
    DROP CONSTRAINT reservas_reembolso_completo,
    DROP CONSTRAINT reservas_reembolso_tope;
DROP INDEX reservas_reembolsadas_idx;
ALTER TABLE reservas_zona
    DROP COLUMN reembolsada_en,
    DROP COLUMN reembolso_valor,
    DROP COLUMN reembolsada_por_id;

-- 3. Convivencia: si al abrir la votación ningún consejero puede votar (todos residen en la
--    unidad o no hay consejo), el proceso queda PENDIENTE_INSTANCIA con la ronda que estaba por
--    abrirse. No corre ningún plazo en contra de la unidad; la administración reabre la
--    votación, registra la decisión de la asamblea con el acta o archiva.
ALTER TABLE procesos_sancion DROP CONSTRAINT procesos_sancion_estado_check,
    ADD CONSTRAINT procesos_sancion_estado_check CHECK (estado IN (
        'ABIERTO', 'CITADO_A_DESCARGOS', 'EN_DECISION', 'SANCIONADO', 'ARCHIVADO',
        'EN_RECURSO', 'EN_FIRME', 'PENDIENTE_INSTANCIA')),
    ADD CONSTRAINT procesos_pendiente_instancia_ronda
        CHECK (estado <> 'PENDIENTE_INSTANCIA' OR ronda IS NOT NULL);

ALTER TABLE actuaciones_sancion DROP CONSTRAINT actuaciones_sancion_tipo_check,
    ADD CONSTRAINT actuaciones_sancion_tipo_check CHECK (tipo IN (
        'APERTURA', 'CITACION', 'DESCARGOS', 'PRUEBA', 'DECISION', 'RECURSO',
        'DECISION_RECURSO', 'ARCHIVO', 'FIRMEZA', 'IMPEDIMENTO', 'SIN_INSTANCIA',
        'REAPERTURA', 'REMISION_ASAMBLEA'));

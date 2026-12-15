-- Anular pagos aprobados y cuentas de cobro (README, sección 6.4).
--
-- Anular es un reverso fechado el día de la anulación, nunca un borrado: el pago o la cuenta
-- quedan con su número (no se reutiliza), sus aplicaciones quedan marcadas como revertidas y la
-- contabilidad lee el reverso en el mes en que se anuló, sin cambiar los meses ya exportados.

-- -- Cuentas de cobro ---------------------------------------------------------------------------

ALTER TABLE cuentas_cobro
    ADD COLUMN anulada_por_id    uuid REFERENCES usuarios (id),
    ADD COLUMN anulada_en        timestamptz,
    ADD COLUMN motivo_anulacion  text,
    -- Cuenta anulada que esta reemplaza (refacturación de la unidad y el periodo).
    ADD COLUMN refactura_de_id   uuid REFERENCES cuentas_cobro (id),
    DROP CONSTRAINT cuentas_cobro_estado_check,
    -- PAGADA sigue atada a lo pagado, salvo en la anulada (una cuenta de valor cero).
    DROP CONSTRAINT cuentas_cobro_check3,
    ADD CONSTRAINT cuentas_cobro_pagada CHECK (
        estado = 'ANULADA'
        OR (estado = 'PAGADA') = (capital_pagado = valor_capital AND interes_pagado = valor_interes_mora)
    ),
    ADD CONSTRAINT cuentas_cobro_estado_check
        CHECK (estado IN ('PENDIENTE', 'PAGO_PARCIAL', 'PAGADA', 'VENCIDA', 'ANULADA')),
    ADD CONSTRAINT cuentas_cobro_anulacion CHECK (
        (estado = 'ANULADA') = (anulada_en IS NOT NULL)
        AND (anulada_en IS NULL OR (
            anulada_por_id IS NOT NULL
            AND length(btrim(motivo_anulacion)) BETWEEN 10 AND 500
            -- Lo pagado se libera como saldo a favor de los pagos al anular.
            AND capital_pagado = 0 AND interes_pagado = 0))
    );

-- Una unidad tiene una sola cuenta vigente por periodo; la anulada no impide refacturar.
ALTER TABLE cuentas_cobro DROP CONSTRAINT cuentas_cobro_unidad_id_periodo_key;
CREATE UNIQUE INDEX cuentas_cobro_unidad_periodo_idx ON cuentas_cobro (unidad_id, periodo)
    WHERE estado <> 'ANULADA';

-- La cuenta anulada no le debe nada a la unidad: su saldo es cero (los intereses causados y el
-- valor facturado quedan en la cuenta como historia).
ALTER TABLE cuentas_cobro DROP COLUMN saldo_pendiente;
ALTER TABLE cuentas_cobro ADD COLUMN saldo_pendiente bigint GENERATED ALWAYS AS (
    CASE WHEN estado = 'ANULADA' THEN 0
         ELSE valor_capital - capital_pagado + valor_interes_mora - interes_pagado END
) STORED;

DROP INDEX cuentas_con_saldo_idx;
CREATE INDEX cuentas_con_saldo_idx ON cuentas_cobro (unidad_id, fecha_vencimiento)
    WHERE estado NOT IN ('PAGADA', 'ANULADA');

-- Un cargo de parqueadero o una multa liberados de una cuenta anulada entran en otra cuenta:
-- la unicidad ya no es global sino entre las cuentas vigentes.
ALTER TABLE cuenta_cobro_items
    DROP CONSTRAINT cuenta_cobro_items_cobro_parqueadero_id_key,
    DROP CONSTRAINT cuenta_cobro_items_proceso_sancion_id_key;
CREATE INDEX items_cobro_parqueadero_idx ON cuenta_cobro_items (cobro_parqueadero_id)
    WHERE cobro_parqueadero_id IS NOT NULL;
CREATE INDEX items_proceso_sancion_idx ON cuenta_cobro_items (proceso_sancion_id)
    WHERE proceso_sancion_id IS NOT NULL;

CREATE FUNCTION cuenta_cobro_items_cargo_vigente_unico() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (NEW.cobro_parqueadero_id IS NOT NULL OR NEW.proceso_sancion_id IS NOT NULL)
       AND EXISTS (
           SELECT 1 FROM cuenta_cobro_items i
             JOIN cuentas_cobro c ON c.id = i.cuenta_cobro_id
            WHERE c.estado <> 'ANULADA' AND i.id <> NEW.id
              AND (i.cobro_parqueadero_id = NEW.cobro_parqueadero_id
                   OR i.proceso_sancion_id = NEW.proceso_sancion_id))
    THEN
        RAISE EXCEPTION 'El cargo ya está incluido en una cuenta de cobro vigente';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER cuenta_cobro_items_cargo_vigente
    BEFORE INSERT OR UPDATE ON cuenta_cobro_items
    FOR EACH ROW EXECUTE FUNCTION cuenta_cobro_items_cargo_vigente_unico();

-- -- Pagos de cuotas ---------------------------------------------------------------------------

-- ANULADO ya existía para el enlace de Wompi vencido o anulado antes de aprobarse. El pago
-- aprobado que la administración anula se distingue por ``anulado_en``: conserva su recibo y su
-- aprobación (``resuelto_*``), y guarda quién, cuándo, por qué y la devolución hecha por fuera.
ALTER TABLE pagos_cuota
    ADD COLUMN anulado_por_id               uuid REFERENCES usuarios (id),
    ADD COLUMN anulado_en                   timestamptz,
    ADD COLUMN motivo_anulacion             text,
    ADD COLUMN devolucion_fecha             date,
    ADD COLUMN soporte_anulacion_archivo_id uuid,
    ADD FOREIGN KEY (soporte_anulacion_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    DROP CONSTRAINT pagos_cuota_check1,
    ADD CONSTRAINT pagos_cuota_recibo CHECK (
        (numero_recibo IS NOT NULL) = (estado = 'APROBADO' OR anulado_en IS NOT NULL)
    ),
    ADD CONSTRAINT pagos_cuota_anulacion CHECK (
        anulado_en IS NULL OR (
            estado = 'ANULADO'
            AND anulado_por_id IS NOT NULL
            AND length(btrim(motivo_anulacion)) BETWEEN 10 AND 500
            -- Wompi y el recaudo bancario: la devolución se hace por fuera y se declara.
            AND (canal NOT IN ('WOMPI', 'RECAUDO_BANCARIO')
                 OR (devolucion_fecha IS NOT NULL AND soporte_anulacion_archivo_id IS NOT NULL)))
    ),
    ADD CONSTRAINT pagos_cuota_devolucion CHECK (
        anulado_en IS NOT NULL OR (devolucion_fecha IS NULL AND soporte_anulacion_archivo_id IS NULL)
    );
CREATE INDEX pagos_cuota_anulados_idx ON pagos_cuota (conjunto_id, anulado_en)
    WHERE anulado_en IS NOT NULL;

-- Aplicaciones revertidas: no se borran. Dejan de contar en los saldos de la cuenta, en el saldo
-- a favor y en la base de intereses; la contabilidad las reversa el día de ``revertida_en``.
ALTER TABLE aplicaciones_pago
    ADD COLUMN revertida_en  timestamptz,
    ADD COLUMN revertida_por text CHECK (revertida_por IN ('ANULACION_PAGO', 'ANULACION_CUENTA')),
    ADD CONSTRAINT aplicaciones_pago_reverso CHECK ((revertida_en IS NULL) = (revertida_por IS NULL));

-- -- Intereses de mora ---------------------------------------------------------------------------

-- Al anular un pago, la cuenta vuelve a deber desde la fecha del pago y los intereses de los
-- meses ya cerrados se recalculan. La diferencia de un mes anterior al de la anulación se
-- contabiliza el día de la anulación (``fecha``): así el libro de un mes ya exportado no cambia.
CREATE TABLE ajustes_interes_mora (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cuenta_cobro_id uuid NOT NULL REFERENCES cuentas_cobro (id),
    -- Mes de causación cuyo interés cambió.
    periodo         text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    -- Día en que se reconoce la diferencia (posterior al mes ``periodo``).
    fecha           date NOT NULL,
    valor           bigint NOT NULL CHECK (valor <> 0),
    pago_id         uuid REFERENCES pagos_cuota (id),
    creado_en       timestamptz NOT NULL,
    CHECK (to_char(fecha, 'YYYY-MM') > periodo)
);
CREATE INDEX ajustes_interes_cuenta_idx ON ajustes_interes_mora (cuenta_cobro_id, periodo);
CREATE INDEX ajustes_interes_fecha_idx ON ajustes_interes_mora (fecha);

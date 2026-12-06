-- Revisión del módulo de parqueaderos.

-- Cobro complementario: si el anfitrión pagó desde su app antes de que su visitante saliera y
-- el vehículo se quedó más tiempo, al registrar la salida se liquida hasta la hora real y la
-- diferencia se cobra en un cobro nuevo (con su consecutivo y su comprobante) que apunta al
-- original. El cobro ya saldado no se modifica: su pago, su factura y su asiento siguen
-- intactos. Cada ocupación tiene a lo sumo un cobro original y un complemento.
ALTER TABLE cobros_parqueadero
    ADD COLUMN complementa_cobro_id uuid,
    ADD FOREIGN KEY (complementa_cobro_id, conjunto_id)
        REFERENCES cobros_parqueadero (id, conjunto_id),
    ADD CONSTRAINT cobros_complemento_distinto CHECK (complementa_cobro_id <> id),
    -- El complemento siempre se liquida con el vehículo en la salida.
    ADD CONSTRAINT cobros_complemento_en_salida CHECK (complementa_cobro_id IS NULL OR en_salida);
ALTER TABLE cobros_parqueadero DROP CONSTRAINT cobros_parqueadero_ocupacion_id_key;
CREATE UNIQUE INDEX cobros_ocupacion_original_idx ON cobros_parqueadero (ocupacion_id)
    WHERE complementa_cobro_id IS NULL;
CREATE UNIQUE INDEX cobros_ocupacion_complemento_idx ON cobros_parqueadero (ocupacion_id)
    WHERE complementa_cobro_id IS NOT NULL;

-- La referencia de una transferencia a la llave Bre-B no se repite en el conjunto entre los
-- pagos vigentes (por conciliar o aprobados): así un mismo comprobante no salda dos cobros.
-- Si ya hubiera referencias repetidas, el índice no se crea (la aplicación igual valida las
-- nuevas) y se avisa para depurarlas a mano: no se alteran pagos registrados.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM pagos_parqueadero
         WHERE metodo = 'LLAVE_BRE_B' AND estado IN ('POR_CONCILIAR', 'APROBADO')
         GROUP BY conjunto_id, upper(btrim(referencia_transferencia))
        HAVING count(*) > 1
    ) THEN
        RAISE WARNING 'Hay referencias de llave Bre-B repetidas: no se creó el índice único';
    ELSE
        CREATE UNIQUE INDEX pagos_llave_referencia_idx
            ON pagos_parqueadero (conjunto_id, upper(btrim(referencia_transferencia)))
            WHERE metodo = 'LLAVE_BRE_B' AND estado IN ('POR_CONCILIAR', 'APROBADO');
    END IF;
END
$$;

-- Pagos pendientes de un cobro: se anulan antes de crear otro pago o de saldar el cobro.
CREATE INDEX pagos_cobro_pendientes_idx ON pagos_parqueadero (cobro_id)
    WHERE estado = 'PENDIENTE';

-- Un sorteo solo se repite sobre las mismas celdas si antes se anula, con motivo. Al anularlo
-- terminan las asignaciones que siguen vigentes.
ALTER TABLE sorteos_parqueaderos
    ADD COLUMN anulado_en       timestamptz,
    ADD COLUMN anulado_por_id   uuid REFERENCES usuarios (id),
    ADD COLUMN motivo_anulacion text,
    ADD CONSTRAINT sorteos_anulacion_completa CHECK (
        (anulado_en IS NULL AND anulado_por_id IS NULL AND motivo_anulacion IS NULL)
        OR (anulado_en IS NOT NULL AND anulado_por_id IS NOT NULL
            AND length(btrim(motivo_anulacion)) > 0));

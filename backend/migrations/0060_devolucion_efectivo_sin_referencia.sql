-- Una devolución en efectivo no tiene referencia (no hay transacción ni consignación que
-- citar): la referencia solo es obligatoria para los demás medios.
ALTER TABLE devoluciones_reserva
    DROP CONSTRAINT devoluciones_reserva_check4,
    ADD CONSTRAINT devoluciones_reserva_pagada_completa CHECK (
        estado <> 'PAGADA' OR migrada
        OR (medio IS NOT NULL AND fecha_pago IS NOT NULL AND pagada_por_id IS NOT NULL
            AND (referencia IS NOT NULL OR medio = 'EFECTIVO'))
    );

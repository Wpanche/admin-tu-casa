-- Reserva con alquiler en tres pasos: la administración aprueba el uso (APROBADA), quien reservó
-- paga y sube el comprobante, y la administración confirma solo cuando verifica que el dinero
-- entró a las cuentas del conjunto (CONFIRMADA). No se reciben pagos en efectivo. Una zona con
-- alquiler que no requiere aprobación empieza en APROBADA. ``aprobada_en`` cuenta el plazo para
-- pagar (las mismas horas de espera del conjunto).
ALTER TABLE reservas_zona ADD COLUMN aprobada_en timestamptz;

ALTER TABLE reservas_zona DROP CONSTRAINT reservas_zona_estado_check;
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_estado_check CHECK (estado IN (
    'PENDIENTE_PAGO', 'APROBADA', 'CONFIRMADA', 'RECHAZADA', 'CANCELADA'));
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_aprobada_check
    CHECK (estado <> 'APROBADA' OR aprobada_en IS NOT NULL);

-- La aprobada sin pagar también aparta la franja.
ALTER TABLE reservas_zona DROP CONSTRAINT reservas_zona_sin_cruces;
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_sin_cruces EXCLUDE USING gist (
    zona_comun_id WITH =,
    tsrange(fecha_reserva + hora_inicio, fin_franja(fecha_reserva, hora_inicio, hora_fin)) WITH &&
) WHERE (estado IN ('PENDIENTE_PAGO', 'APROBADA', 'CONFIRMADA'));

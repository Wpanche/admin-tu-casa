-- Pago del alquiler de una reserva de residente: quien reservó transfiere (por ejemplo a la
-- llave Bre-B del conjunto) y sube el comprobante; la reserva sigue pendiente hasta que la
-- administración lo verifica y la confirma. Si el comprobante no sirve, la administración lo
-- devuelve con motivo y se puede reportar de nuevo.
ALTER TABLE reservas_zona
    ADD COLUMN pago_reportado_en       timestamptz,
    ADD COLUMN pago_referencia         text CHECK (length(pago_referencia) BETWEEN 1 AND 60),
    ADD COLUMN pago_comprobante_id     uuid,
    ADD COLUMN pago_devuelto_motivo    text CHECK (length(btrim(pago_devuelto_motivo)) > 0),
    ADD FOREIGN KEY (pago_comprobante_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    ADD CHECK ((pago_reportado_en IS NULL) = (pago_comprobante_id IS NULL));

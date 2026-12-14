-- Imputación del pago de un arrendatario (README, secciones 6.4 y 9).
--
-- El arrendatario (y el familiar de su hogar) no ve las deudas de la unidad anteriores a su
-- arriendo, así que su pago tampoco puede ir a ellas: se imputa solo a las cuentas desde el
-- primer periodo que ve. Se guarda al registrar el pago porque al aprobarlo (días después, o
-- por el webhook de Wompi) el arriendo pudo haber terminado. NULL: el pago se imputa como
-- siempre, de la cuenta más antigua a la más reciente (propietario, administración, recaudo).
ALTER TABLE pagos_cuota
    ADD COLUMN imputar_desde_periodo text
        CHECK (imputar_desde_periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$');

-- Revisión del módulo de egresos, radicación y presupuesto.
--
-- Un proveedor es único por su NIT sin dígito de verificación ni ceros a la izquierda: antes
-- ``900123456`` y ``900123456-7`` podían ser dos proveedores, y el acumulado por proveedor que
-- decide la unanimidad se partía entre los dos.

DROP INDEX proveedores_nit_idx;
CREATE UNIQUE INDEX proveedores_nit_idx
    ON proveedores (conjunto_id, (ltrim(split_part(nit, '-', 1), '0')));

-- Retenciones en la fuente (y otras) que el conjunto descuenta al pagar: el banco debita el
-- neto, no el total de la factura.
ALTER TABLE egresos
    ADD COLUMN retenciones bigint NOT NULL DEFAULT 0,
    ADD CONSTRAINT egresos_retenciones_chk CHECK (retenciones >= 0 AND retenciones < valor);

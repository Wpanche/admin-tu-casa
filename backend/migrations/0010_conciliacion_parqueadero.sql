-- Fase 10: conciliación de los pagos de parqueadero por llave Bre-B (README, 5.4 y 6.6). El
-- guarda registra la transferencia y el pago queda POR_CONCILIAR; el ADMIN lo liga a su
-- movimiento del extracto bancario importado y el pago pasa a APROBADO.

ALTER TABLE pagos_parqueadero
    ADD COLUMN movimiento_bancario_id uuid UNIQUE,
    ADD COLUMN conciliado_por_id      uuid REFERENCES usuarios (id),
    ADD COLUMN conciliado_en          timestamptz,
    ADD FOREIGN KEY (movimiento_bancario_id, conjunto_id)
        REFERENCES movimientos_bancarios (id, conjunto_id),
    ADD CHECK (movimiento_bancario_id IS NULL OR metodo = 'LLAVE_BRE_B'),
    ADD CHECK ((movimiento_bancario_id IS NULL) = (conciliado_en IS NULL)),
    ADD CHECK ((conciliado_en IS NULL) = (conciliado_por_id IS NULL));

CREATE INDEX pagos_parqueadero_por_conciliar_idx
    ON pagos_parqueadero (conjunto_id, creado_en)
    WHERE estado = 'POR_CONCILIAR';

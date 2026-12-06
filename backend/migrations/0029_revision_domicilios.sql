-- Revisión del módulo de comercio vecinal y domicilios.

-- Pedidos que una app canceló. Si ``pedido.cancelado`` llega antes que ``pedido.en_camino``
-- (las colas de las apps no garantizan el orden), el anuncio posterior se rechaza en lugar de
-- dejar un domicilio fantasma en portería. La referencia del pedido es única por app, igual que
-- en ``domicilios_esperados``. Se purgan con los eventos de domicilios.
CREATE TABLE pedidos_domicilios_cancelados (
    proveedor_id       uuid NOT NULL REFERENCES proveedores_domicilios (id),
    referencia_pedido  text NOT NULL CHECK (length(referencia_pedido) BETWEEN 1 AND 100),
    vinculacion_id     uuid NOT NULL REFERENCES vinculaciones_domicilios (id),
    cancelado_en       timestamptz NOT NULL,
    PRIMARY KEY (proveedor_id, referencia_pedido)
);
CREATE INDEX pedidos_domicilios_cancelados_purga_idx
    ON pedidos_domicilios_cancelados (cancelado_en);

-- Purga de eventos con las apps: solo los cerrados, por antigüedad.
CREATE INDEX eventos_domicilios_purga_idx
    ON eventos_domicilios (proveedor_id, actualizado_en)
    WHERE estado IN ('PROCESADO', 'RECHAZADO', 'ENVIADO', 'FALLIDO');

-- Domicilios que siguen adentro: la lista de portería y el cierre automático buscan por la hora
-- de entrada del registro de acceso.
CREATE INDEX domicilios_esperados_adentro_idx
    ON domicilios_esperados (registro_acceso_id) WHERE estado = 'INGRESO';

-- Emprendimientos rechazados o retirados: pasada la retención se borran sus canales de
-- contacto y sus fotos. Un emprendimiento anonimizado ya no tiene canal de contacto.
ALTER TABLE emprendimientos ADD COLUMN anonimizado_en timestamptz;
ALTER TABLE emprendimientos DROP CONSTRAINT emprendimientos_check;
ALTER TABLE emprendimientos ADD CONSTRAINT emprendimientos_contacto_check
    CHECK (anonimizado_en IS NOT NULL
           OR whatsapp IS NOT NULL OR telefono IS NOT NULL OR sitio_web IS NOT NULL);
ALTER TABLE emprendimientos ADD CONSTRAINT emprendimientos_anonimizado_check
    CHECK (anonimizado_en IS NULL OR (estado IN ('RECHAZADO', 'RETIRADO')
                                      AND whatsapp IS NULL AND telefono IS NULL
                                      AND sitio_web IS NULL AND cardinality(foto_ids) = 0));
CREATE INDEX emprendimientos_retencion_idx
    ON emprendimientos (conjunto_id, actualizado_en)
    WHERE anonimizado_en IS NULL AND estado IN ('RECHAZADO', 'RETIRADO');

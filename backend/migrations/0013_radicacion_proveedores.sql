-- Fase 14: radicación de facturas electrónicas y cuentas de cobro de proveedores.
--
-- La administración (o el proveedor con su enlace de radicación) carga el documento; la
-- bandeja lo guarda con sus datos y, cuando se decide pagarlo, se convierte en un egreso que
-- sigue el flujo de aprobación del consejo. Un documento devuelto no se borra.

-- Enlace para que un proveedor radique sin cuenta en tuCasa. Solo se guarda el hash del token.
CREATE TABLE enlaces_radicacion (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id   uuid NOT NULL REFERENCES conjuntos (id),
    proveedor_id  uuid NOT NULL,
    token_hash    text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    correo        text CHECK (correo IS NULL OR length(correo) BETWEEN 3 AND 254),
    creado_por_id uuid NOT NULL REFERENCES usuarios (id),
    creado_en     timestamptz NOT NULL,
    vence_en      timestamptz NOT NULL CHECK (vence_en > creado_en),
    revocado_en   timestamptz,
    UNIQUE (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id)
);
-- Un proveedor tiene a lo sumo un enlace sin revocar: crear uno nuevo revoca el anterior.
CREATE UNIQUE INDEX enlaces_radicacion_vigente_idx
    ON enlaces_radicacion (proveedor_id) WHERE revocado_en IS NULL;

CREATE TABLE radicados_proveedor (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    anio                integer NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    consecutivo         integer NOT NULL CHECK (consecutivo > 0),
    proveedor_id        uuid NOT NULL,
    tipo                text NOT NULL CHECK (tipo IN ('FACTURA_ELECTRONICA', 'CUENTA_COBRO')),
    numero_documento    text NOT NULL CHECK (length(btrim(numero_documento)) BETWEEN 1 AND 50),
    fecha_emision       date NOT NULL,
    fecha_vencimiento   date CHECK (fecha_vencimiento IS NULL OR fecha_vencimiento >= fecha_emision),
    valor               bigint NOT NULL CHECK (valor > 0),
    iva                 bigint NOT NULL DEFAULT 0 CHECK (iva >= 0 AND iva < valor),
    cufe                text CHECK (cufe IS NULL OR cufe ~ '^[0-9a-f]{96}$'),
    concepto            text NOT NULL CHECK (length(btrim(concepto)) BETWEEN 1 AND 500),
    documento_archivo_id uuid NOT NULL,
    xml_archivo_id      uuid,
    origen              text NOT NULL CHECK (origen IN ('ADMINISTRACION', 'PROVEEDOR')),
    radicado_por_id     uuid REFERENCES usuarios (id),
    enlace_id           uuid,
    radicado_en         timestamptz NOT NULL,
    estado              text NOT NULL DEFAULT 'RADICADO'
                            CHECK (estado IN ('RADICADO', 'EN_EGRESO', 'DEVUELTO')),
    egreso_id           uuid,
    motivo_devolucion   text CHECK (motivo_devolucion IS NULL
                                    OR length(btrim(motivo_devolucion)) BETWEEN 1 AND 1000),
    resuelto_por_id     uuid REFERENCES usuarios (id),
    resuelto_en         timestamptz,
    -- Aviso a la administración de que el documento está por vencer sin egreso.
    avisado_vencimiento_en timestamptz,
    UNIQUE (conjunto_id, anio, consecutivo),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    FOREIGN KEY (documento_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (xml_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (enlace_id, conjunto_id) REFERENCES enlaces_radicacion (id, conjunto_id),
    FOREIGN KEY (egreso_id) REFERENCES egresos (id),
    CHECK ((tipo = 'FACTURA_ELECTRONICA') = (cufe IS NOT NULL AND xml_archivo_id IS NOT NULL)),
    CHECK ((origen = 'PROVEEDOR') = (enlace_id IS NOT NULL)),
    CHECK ((origen = 'ADMINISTRACION') = (radicado_por_id IS NOT NULL)),
    CHECK ((estado = 'EN_EGRESO') = (egreso_id IS NOT NULL)),
    CHECK ((estado = 'DEVUELTO') = (motivo_devolucion IS NOT NULL))
);
-- Un mismo documento no se radica dos veces mientras siga vigente (los devueltos no cuentan).
CREATE UNIQUE INDEX radicados_numero_idx
    ON radicados_proveedor (conjunto_id, proveedor_id, upper(numero_documento))
    WHERE estado <> 'DEVUELTO';
CREATE UNIQUE INDEX radicados_cufe_idx
    ON radicados_proveedor (conjunto_id, cufe)
    WHERE cufe IS NOT NULL AND estado <> 'DEVUELTO';
CREATE UNIQUE INDEX radicados_egreso_idx ON radicados_proveedor (egreso_id) WHERE egreso_id IS NOT NULL;
CREATE INDEX radicados_bandeja_idx ON radicados_proveedor (conjunto_id, estado, radicado_en DESC);
CREATE INDEX radicados_enlace_idx ON radicados_proveedor (enlace_id, radicado_en DESC)
    WHERE enlace_id IS NOT NULL;

-- Días antes del vencimiento en que se avisa a la administración (0 = no avisar).
ALTER TABLE configuracion_egresos
    ADD COLUMN dias_aviso_vencimiento integer NOT NULL DEFAULT 3
        CHECK (dias_aviso_vencimiento BETWEEN 0 AND 30);

-- Corrección: un egreso en borrador se puede anular (README, 6.11), pero la regla «borrador
-- si y solo si no se ha enviado» lo impedía porque un borrador anulado nunca se envió.
DO $$
DECLARE
    nombre text;
BEGIN
    FOR nombre IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'egresos'::regclass AND contype = 'c'
           AND pg_get_constraintdef(oid) = 'CHECK (((estado = ''BORRADOR''::text) = (enviado_en IS NULL)))'
    LOOP
        EXECUTE format('ALTER TABLE egresos DROP CONSTRAINT %I', nombre);
    END LOOP;
END $$;
ALTER TABLE egresos
    ADD CONSTRAINT egresos_borrador_sin_envio_check
        CHECK (estado <> 'BORRADOR' OR enviado_en IS NULL),
    ADD CONSTRAINT egresos_enviado_o_anulado_check
        CHECK (enviado_en IS NOT NULL OR estado IN ('BORRADOR', 'ANULADO'));

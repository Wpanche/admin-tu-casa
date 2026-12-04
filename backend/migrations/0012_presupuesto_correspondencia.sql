-- Fase 13: presupuesto anual aprobado por la asamblea y su ejecución, y avisos de
-- correspondencia (entrega y recordatorio de lo que sigue en portería).

-- -- Presupuesto --------------------------------------------------------------------------

-- Otros ingresos que se esperan en el año (parqueaderos de visitantes, alquiler de zonas,
-- rendimientos…). Reducen lo que se reparte en cuotas. Los gastos son el presupuesto de cada
-- categoría de egreso (presupuestos_egreso).
CREATE TABLE ingresos_presupuesto (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    anio        integer NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    nombre      text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 100),
    valor       bigint NOT NULL CHECK (valor > 0)
);
CREATE UNIQUE INDEX ingresos_presupuesto_nombre_idx
    ON ingresos_presupuesto (conjunto_id, anio, lower(nombre));

-- Versión del presupuesto que aprobó la asamblea. No se modifica: una reforma aprobada por
-- la asamblea es una versión nueva con su propia acta. La ejecución se mide contra la última.
CREATE TABLE presupuestos_aprobados (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    anio             integer NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    version          integer NOT NULL CHECK (version > 0),
    fecha_asamblea   date NOT NULL,
    acta_archivo_id  uuid NOT NULL,
    -- [{"categoriaId", "nombre", "valor"}] y [{"nombre", "valor"}] tal como se aprobaron.
    gastos           jsonb NOT NULL CHECK (jsonb_typeof(gastos) = 'array'),
    ingresos         jsonb NOT NULL CHECK (jsonb_typeof(ingresos) = 'array'),
    porcentaje_fondo numeric(5, 2) NOT NULL CHECK (porcentaje_fondo BETWEEN 1 AND 100),
    -- Cuota ordinaria mensual de todo el conjunto (antes del fondo de imprevistos).
    cuota_mensual    bigint NOT NULL CHECK (cuota_mensual >= 0),
    observaciones    text CHECK (length(observaciones) <= 2000),
    aprobado_por_id  uuid NOT NULL REFERENCES usuarios (id),
    aprobado_en      timestamptz NOT NULL,
    FOREIGN KEY (acta_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (conjunto_id, anio, version)
);

-- Alerta de control cuando lo pagado en una categoría supera su presupuesto aprobado.
ALTER TABLE alertas_control DROP CONSTRAINT alertas_control_tipo_check;
ALTER TABLE alertas_control ADD CONSTRAINT alertas_control_tipo_check CHECK (tipo IN (
    'PAGO_SIN_RESPALDO', 'SOPORTE_DUPLICADO', 'EXONERACION_ALTA', 'DIFERENCIA_CAJA',
    'CAMBIO_CONFIGURACION', 'DEBITO_SIN_EGRESO', 'EGRESO_NO_RATIFICADO',
    'PRESUPUESTO_EXCEDIDO'));

-- -- Correspondencia ----------------------------------------------------------------------

-- Días en portería tras los que se recuerda al residente lo que no ha recogido (0 = nunca).
ALTER TABLE configuracion_porteria
    ADD COLUMN dias_recordatorio_correspondencia integer NOT NULL DEFAULT 3
        CHECK (dias_recordatorio_correspondencia BETWEEN 0 AND 30);

ALTER TABLE correspondencia ADD COLUMN recordado_en timestamptz;

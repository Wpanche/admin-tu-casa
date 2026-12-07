-- Suscripciones: alta de conjuntos con suscripción, gracia de los conjuntos que no la tienen y
-- reactivación de una suscripción cancelada (README, Fase 8, «Alta con suscripción y
-- reactivación»).
--
-- 1. Parámetros de la plataforma para los conjuntos sin suscripción: días de gracia cuando no
--    había tarifa base vigente al crear el conjunto y días de anticipación del aviso. Una sola
--    fila; los valores iniciales son los DEFAULT de la tabla (si la fila falta, la aplicación
--    la crea con ellos) y el SUPER_ADMIN los cambia desde *Tarifa y facturación*.
-- 2. Avisos ya enviados a la administración de un conjunto sin suscripción (por vencer y
--    vencida), para no repetirlos cada día.
-- 3. Reactivación: inicio del cobro después de reactivar y el historial de reactivaciones.
--
-- Datos existentes (se documenta en el README):
-- - No se crean suscripciones: elegir la periodicidad y la fecha de inicio es del SUPER_ADMIN.
--   Los conjuntos que hoy no tienen suscripción se tratan como en prueba desde su fecha de
--   creación (los días de prueba de la tarifa vigente ese día o, si no había, los días de
--   gracia de la fila de parámetros). Al vencer, la administración queda en solo lectura hasta
--   que se registre la suscripción.

-- 1. Parámetros -----------------------------------------------------------------------------

CREATE TABLE parametros_suscripcion (
    unica                       boolean PRIMARY KEY DEFAULT true CHECK (unica),
    -- Días de acceso completo de un conjunto sin suscripción cuando no había tarifa base
    -- vigente en su fecha de creación.
    dias_gracia_sin_suscripcion integer NOT NULL DEFAULT 30
                                CHECK (dias_gracia_sin_suscripcion BETWEEN 0 AND 365),
    -- Días antes del vencimiento en que se avisa a la administración.
    dias_aviso_fin_gracia       integer NOT NULL DEFAULT 7
                                CHECK (dias_aviso_fin_gracia BETWEEN 1 AND 60),
    actualizado_por_id          uuid REFERENCES usuarios (id),
    actualizado_en              timestamptz NOT NULL DEFAULT now()
);

INSERT INTO parametros_suscripcion DEFAULT VALUES;

-- 2. Avisos de la gracia --------------------------------------------------------------------

CREATE TABLE avisos_gracia_suscripcion (
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    motivo      text NOT NULL CHECK (motivo IN ('POR_VENCER', 'VENCIDA')),
    -- Último día de acceso completo que se avisó: si cambia (otro parámetro), se avisa de nuevo.
    gracia_hasta date NOT NULL,
    avisado_en  timestamptz NOT NULL,
    PRIMARY KEY (conjunto_id, motivo, gracia_hasta)
);

-- 3. Reactivación ---------------------------------------------------------------------------

-- Primer día que se cobra después de la última reactivación: los periodos se anclan aquí y el
-- tiempo que estuvo cancelada no se cobra.
ALTER TABLE suscripciones ADD COLUMN reanudada_desde date;

CREATE TABLE reactivaciones_suscripcion (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    suscripcion_id     uuid NOT NULL REFERENCES suscripciones (id),
    -- Datos de la cancelación que se deja atrás (la suscripción los borra al reactivarse).
    cancelada_en       timestamptz NOT NULL,
    motivo_cancelacion text NOT NULL,
    motivo             text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 1 AND 500),
    -- Primer día que se cobra después de reactivar.
    inicio_cobro       date NOT NULL,
    reactivada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    reactivada_en      timestamptz NOT NULL
);
CREATE INDEX reactivaciones_suscripcion_idx ON reactivaciones_suscripcion (suscripcion_id);

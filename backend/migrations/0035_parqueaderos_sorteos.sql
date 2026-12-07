-- Pagos duplicados de parqueadero con cierre registrado y compromiso previo (hash) en los
-- sorteos de parqueaderos y de auditores.

-- Bandeja de pagos duplicados de parqueadero. Cuando Wompi aprueba un pago de un cobro que ya
-- estaba saldado (o cuyo valor cambió), el dinero llegó pero no salda nada: el pago queda en
-- esta bandeja hasta que la administración registre qué hizo con él (lo devolvió, lo abonó a
-- otra obligación de la unidad u otra resolución), con motivo y fecha. Un cierre no se modifica
-- ni se reabre, y las filas no se borran.
CREATE TABLE pagos_parqueadero_duplicados (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    pago_id          uuid NOT NULL UNIQUE REFERENCES pagos_parqueadero (id),
    cobro_id         uuid NOT NULL,
    monto            integer NOT NULL CHECK (monto > 0),
    -- COBRO_SALDADO: el cobro ya estaba pagado; VALOR_DISTINTO: el cobro seguía pendiente pero
    -- el valor del pago ya no coincidía.
    causa            text NOT NULL CHECK (causa IN ('COBRO_SALDADO', 'VALOR_DISTINTO')),
    detectado_en     timestamptz NOT NULL,
    estado           text NOT NULL DEFAULT 'ABIERTO' CHECK (estado IN ('ABIERTO', 'CERRADO')),
    resolucion       text CHECK (resolucion IN ('DEVUELTO', 'ABONADO_A_UNIDAD', 'OTRO')),
    motivo           text CHECK (length(motivo) <= 1000),
    fecha_resolucion date,
    cerrado_por_id   uuid REFERENCES usuarios (id),
    cerrado_en       timestamptz,
    FOREIGN KEY (cobro_id, conjunto_id) REFERENCES cobros_parqueadero (id, conjunto_id),
    CONSTRAINT duplicados_cierre_completo CHECK (
        (estado = 'ABIERTO' AND resolucion IS NULL AND motivo IS NULL
         AND fecha_resolucion IS NULL AND cerrado_por_id IS NULL AND cerrado_en IS NULL)
        OR (estado = 'CERRADO' AND resolucion IS NOT NULL AND length(btrim(motivo)) > 0
            AND fecha_resolucion IS NOT NULL AND cerrado_por_id IS NOT NULL
            AND cerrado_en IS NOT NULL))
);
CREATE INDEX duplicados_conjunto_idx
    ON pagos_parqueadero_duplicados (conjunto_id, detectado_en DESC);
CREATE INDEX duplicados_abiertos_idx
    ON pagos_parqueadero_duplicados (conjunto_id) WHERE estado = 'ABIERTO';

CREATE FUNCTION pagos_duplicados_cierre_definitivo() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Los pagos duplicados de parqueadero no se borran';
    END IF;
    IF OLD.estado = 'CERRADO' THEN
        RAISE EXCEPTION 'El pago duplicado % ya está cerrado: su cierre no se modifica', OLD.id;
    END IF;
    IF (to_jsonb(NEW) - '{estado,resolucion,motivo,fecha_resolucion,cerrado_por_id,cerrado_en}'::text[])
       IS DISTINCT FROM
       (to_jsonb(OLD) - '{estado,resolucion,motivo,fecha_resolucion,cerrado_por_id,cerrado_en}'::text[])
    THEN
        RAISE EXCEPTION 'Los datos del pago duplicado % no se modifican', OLD.id;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pagos_duplicados_cierre_definitivo
    BEFORE UPDATE OR DELETE ON pagos_parqueadero_duplicados
    FOR EACH ROW EXECUTE FUNCTION pagos_duplicados_cierre_definitivo();

-- Los duplicados ya avisados (quedaron en la auditoría) entran a la bandeja abiertos.
INSERT INTO pagos_parqueadero_duplicados (conjunto_id, pago_id, cobro_id, monto, causa, detectado_en)
SELECT DISTINCT ON (p.id)
       p.conjunto_id, p.id, p.cobro_id, p.monto,
       CASE WHEN c.estado = 'PENDIENTE' THEN 'VALOR_DISTINTO' ELSE 'COBRO_SALDADO' END,
       a.creado_en
  FROM audit_log a
  JOIN pagos_parqueadero p ON p.id::text = a.entidad_id AND p.conjunto_id = a.conjunto_id
  JOIN cobros_parqueadero c ON c.id = p.cobro_id
 WHERE a.accion = 'PAGO_DUPLICADO_PARQUEADERO' AND a.entidad = 'pago_parqueadero'
 ORDER BY p.id, a.creado_en;

-- Compromiso previo de los sorteos: antes de sortear se publica el SHA-256 de la semilla
-- (secreta hasta el sorteo) seguida de un salto de línea y la lista canónica de participantes.
-- Al sortear se usa esa semilla y se revela: cualquiera recalcula el hash y repite el sorteo.
-- Lo que entra al hash no se modifica nunca; para cambiar la lista se anula el compromiso (con
-- motivo, queda auditado y revela su semilla) y se publica uno nuevo.
CREATE FUNCTION compromiso_sorteo_inmutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Los compromisos de sorteo no se borran';
    END IF;
    IF OLD.estado <> 'PUBLICADO' THEN
        RAISE EXCEPTION 'El compromiso de sorteo % ya está %', OLD.id, lower(OLD.estado);
    END IF;
    -- TG_ARGV: las columnas que cambian al ejecutar o anular el compromiso.
    IF (to_jsonb(NEW) - TG_ARGV) IS DISTINCT FROM (to_jsonb(OLD) - TG_ARGV) THEN
        RAISE EXCEPTION 'El compromiso de sorteo % no se modifica: anúlalo y publica otro', OLD.id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TABLE compromisos_sorteo_parqueaderos (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    publicado_por_id uuid NOT NULL REFERENCES usuarios (id),
    publicado_en     timestamptz NOT NULL,
    vigencia_hasta   date NOT NULL,
    hash             text NOT NULL CHECK (hash ~ '^[0-9a-f]{64}$'),
    semilla          text NOT NULL CHECK (semilla ~ '^[0-9a-f]{64}$'),
    -- Viviendas (ordenadas por identificador) y celdas (en el orden del algoritmo).
    participantes    jsonb NOT NULL,
    celdas           jsonb NOT NULL,
    lista_canonica   text NOT NULL,
    estado           text NOT NULL DEFAULT 'PUBLICADO'
                     CHECK (estado IN ('PUBLICADO', 'EJECUTADO', 'ANULADO')),
    sorteo_id        uuid UNIQUE,
    ejecutado_en     timestamptz,
    anulado_en       timestamptz,
    anulado_por_id   uuid REFERENCES usuarios (id),
    motivo_anulacion text,
    FOREIGN KEY (sorteo_id, conjunto_id) REFERENCES sorteos_parqueaderos (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK ((estado = 'EJECUTADO') = (sorteo_id IS NOT NULL AND ejecutado_en IS NOT NULL)),
    CHECK ((estado = 'ANULADO') = (anulado_en IS NOT NULL)),
    CHECK ((anulado_en IS NULL AND anulado_por_id IS NULL AND motivo_anulacion IS NULL)
           OR (anulado_en IS NOT NULL AND anulado_por_id IS NOT NULL
               AND length(btrim(motivo_anulacion)) > 0))
);
-- Un compromiso publicado a la vez por conjunto: cambiar la lista exige anularlo primero.
CREATE UNIQUE INDEX compromisos_parqueaderos_publicado_idx
    ON compromisos_sorteo_parqueaderos (conjunto_id) WHERE estado = 'PUBLICADO';
CREATE INDEX compromisos_parqueaderos_conjunto_idx
    ON compromisos_sorteo_parqueaderos (conjunto_id, publicado_en DESC);
CREATE TRIGGER compromisos_parqueaderos_inmutables
    BEFORE UPDATE OR DELETE ON compromisos_sorteo_parqueaderos
    FOR EACH ROW EXECUTE FUNCTION compromiso_sorteo_inmutable(
        'estado', 'sorteo_id', 'ejecutado_en', 'anulado_en', 'anulado_por_id', 'motivo_anulacion');

-- Sorteo de auditores: la tarea periódica publica el compromiso del mes con la lista de
-- candidatos elegibles y lo ejecuta en una corrida posterior, pasadas las horas configuradas.
ALTER TABLE configuracion_auditoria
    ADD COLUMN horas_compromiso_sorteo integer NOT NULL DEFAULT 24
        CHECK (horas_compromiso_sorteo BETWEEN 1 AND 168);

CREATE TABLE compromisos_sorteo_auditoria (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    periodo          text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    publicado_en     timestamptz NOT NULL,
    ejecutable_desde timestamptz NOT NULL,
    hash             text NOT NULL CHECK (hash ~ '^[0-9a-f]{64}$'),
    semilla          text NOT NULL CHECK (semilla ~ '^[0-9a-f]{64}$'),
    -- [{"usuarioId", "unidadId", "turnos", "ultimoPeriodo"}] ordenados por usuario.
    candidatos       jsonb NOT NULL,
    lista_canonica   text NOT NULL,
    estado           text NOT NULL DEFAULT 'PUBLICADO'
                     CHECK (estado IN ('PUBLICADO', 'EJECUTADO', 'ANULADO')),
    ejecutado_en     timestamptz,
    anulado_en       timestamptz,
    -- Nulo cuando lo anula el sistema (por ejemplo, porque ya no quedan cupos).
    anulado_por_id   uuid REFERENCES usuarios (id),
    motivo_anulacion text,
    UNIQUE (id, conjunto_id),
    CHECK (ejecutable_desde > publicado_en),
    CHECK ((estado = 'EJECUTADO') = (ejecutado_en IS NOT NULL)),
    CHECK ((estado = 'ANULADO') = (anulado_en IS NOT NULL)),
    CHECK ((anulado_en IS NULL) = (motivo_anulacion IS NULL)),
    CHECK (motivo_anulacion IS NULL OR length(btrim(motivo_anulacion)) > 0)
);
CREATE UNIQUE INDEX compromisos_auditoria_publicado_idx
    ON compromisos_sorteo_auditoria (conjunto_id, periodo) WHERE estado = 'PUBLICADO';
CREATE INDEX compromisos_auditoria_conjunto_idx
    ON compromisos_sorteo_auditoria (conjunto_id, periodo DESC, publicado_en DESC);
-- La hora de ejecución puede adelantarse o aplazarse; lo que entra al hash, no.
CREATE TRIGGER compromisos_auditoria_inmutables
    BEFORE UPDATE OR DELETE ON compromisos_sorteo_auditoria
    FOR EACH ROW EXECUTE FUNCTION compromiso_sorteo_inmutable(
        'estado', 'ejecutable_desde', 'ejecutado_en', 'anulado_en', 'anulado_por_id',
        'motivo_anulacion');

-- Los turnos sorteados con compromiso apuntan a él (los anteriores a esta migración, no).
ALTER TABLE turnos_auditoria
    ADD COLUMN compromiso_id uuid,
    ADD FOREIGN KEY (compromiso_id, conjunto_id)
        REFERENCES compromisos_sorteo_auditoria (id, conjunto_id);
CREATE INDEX turnos_auditoria_compromiso_idx ON turnos_auditoria (compromiso_id)
    WHERE compromiso_id IS NOT NULL;

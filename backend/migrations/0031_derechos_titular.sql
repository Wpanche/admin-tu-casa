-- Derechos de los titulares de datos personales (Ley 1581 de 2012): «Mis datos».

-- 1. Configuración de la plataforma (una sola fila). Los plazos legales en días hábiles
-- (Art. 14: consultas, 10 prorrogables 5; Art. 15: reclamos, 15 prorrogables 8), con cuántos
-- días hábiles de anticipación se avisa a quien atiende, cuántos días se guarda una copia de
-- los datos y cuántos minutos dura su enlace de descarga.
CREATE TABLE configuracion_derechos_titular (
    id                             boolean PRIMARY KEY DEFAULT true CHECK (id),
    dias_habiles_consulta          integer NOT NULL DEFAULT 10 CHECK (dias_habiles_consulta > 0),
    dias_habiles_reclamo           integer NOT NULL DEFAULT 15 CHECK (dias_habiles_reclamo > 0),
    dias_habiles_prorroga_consulta integer NOT NULL DEFAULT 5
                                       CHECK (dias_habiles_prorroga_consulta >= 0),
    dias_habiles_prorroga_reclamo  integer NOT NULL DEFAULT 8
                                       CHECK (dias_habiles_prorroga_reclamo >= 0),
    dias_habiles_aviso_vencimiento integer NOT NULL DEFAULT 2
                                       CHECK (dias_habiles_aviso_vencimiento >= 0),
    dias_retencion_exportacion     integer NOT NULL DEFAULT 7
                                       CHECK (dias_retencion_exportacion BETWEEN 1 AND 30),
    minutos_enlace_exportacion     integer NOT NULL DEFAULT 10
                                       CHECK (minutos_enlace_exportacion BETWEEN 1 AND 60)
);
INSERT INTO configuracion_derechos_titular DEFAULT VALUES;

-- 2. Solicitudes de los titulares. Radicado consecutivo por conjunto y año local
-- (``consecutivos``, tipo SOLICITUD_TITULAR); las de la plataforma (sin conjunto) llevan su
-- propio contador. ``vence_el`` es el último día hábil del plazo (con la prórroga, si la hubo).
CREATE TABLE consecutivos_plataforma (
    tipo   text NOT NULL,
    anio   integer NOT NULL,
    ultimo integer NOT NULL DEFAULT 0 CHECK (ultimo >= 0),
    PRIMARY KEY (tipo, anio)
);

CREATE TABLE solicitudes_titular (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid REFERENCES conjuntos (id),
    titular_id            uuid NOT NULL REFERENCES usuarios (id),
    anio                  integer NOT NULL,
    numero                integer NOT NULL CHECK (numero > 0),
    tipo                  text NOT NULL
                              CHECK (tipo IN ('CONSULTA', 'RECTIFICACION', 'SUPRESION', 'REVOCACION')),
    descripcion           text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 10 AND 5000),
    estado                text NOT NULL DEFAULT 'RADICADA'
                              CHECK (estado IN ('RADICADA', 'EN_TRAMITE', 'RESUELTA', 'RECHAZADA')),
    radicada_en           timestamptz NOT NULL,
    vence_el              date NOT NULL,
    prorrogada_en         timestamptz,
    motivo_prorroga       text CHECK (motivo_prorroga IS NULL
                                      OR length(btrim(motivo_prorroga)) BETWEEN 10 AND 2000),
    respuesta             text CHECK (respuesta IS NULL OR length(btrim(respuesta)) BETWEEN 10 AND 10000),
    respondida_por_id     uuid REFERENCES usuarios (id),
    resuelta_en           timestamptz,
    -- Lo que se conservó al aplicar la supresión, en el orden en que se le informó al titular.
    conservado            text[] NOT NULL DEFAULT '{}',
    supresion_aplicada_en timestamptz,
    aviso_por_vencer_en   timestamptz,
    aviso_vencida_en      timestamptz,
    UNIQUE NULLS NOT DISTINCT (conjunto_id, anio, numero),
    CHECK ((prorrogada_en IS NULL) = (motivo_prorroga IS NULL)),
    CHECK ((estado IN ('RESUELTA', 'RECHAZADA'))
           = (resuelta_en IS NOT NULL AND respuesta IS NOT NULL AND respondida_por_id IS NOT NULL)),
    CHECK (supresion_aplicada_en IS NULL
           OR (estado = 'RESUELTA' AND tipo IN ('SUPRESION', 'REVOCACION')))
);
CREATE INDEX solicitudes_titular_conjunto_idx
    ON solicitudes_titular (conjunto_id, estado, vence_el);
CREATE INDEX solicitudes_titular_titular_idx ON solicitudes_titular (titular_id, radicada_en DESC);
-- Una sola supresión o revocación en trámite por titular y ámbito.
CREATE UNIQUE INDEX solicitudes_titular_supresion_abierta_idx
    ON solicitudes_titular (titular_id, conjunto_id) NULLS NOT DISTINCT
    WHERE tipo IN ('SUPRESION', 'REVOCACION') AND estado IN ('RADICADA', 'EN_TRAMITE');

-- 3. Titulares suprimidos: lo que se conserva por obligación queda bloqueado con esta marca
-- (por conjunto o, sin conjunto, en toda la plataforma). ``parcial``: había obligaciones
-- pendientes y se conservó más de lo habitual (se le explicó al titular en la respuesta).
CREATE TABLE titulares_suprimidos (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id   uuid NOT NULL REFERENCES usuarios (id),
    conjunto_id  uuid REFERENCES conjuntos (id),
    solicitud_id uuid NOT NULL REFERENCES solicitudes_titular (id),
    parcial      boolean NOT NULL,
    suprimido_en timestamptz NOT NULL,
    UNIQUE NULLS NOT DISTINCT (usuario_id, conjunto_id)
);

-- 4. Copias de los datos del titular (derecho de acceso). Un trabajo arma el ZIP, lo sube al
-- almacén privado y la copia queda LISTA hasta ``expira_en``; luego se borra el objeto
-- (EXPIRADA). Una sola copia en preparación por persona.
CREATE TABLE exportaciones_titular (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id           uuid NOT NULL REFERENCES usuarios (id),
    estado               text NOT NULL DEFAULT 'PENDIENTE'
                             CHECK (estado IN ('PENDIENTE', 'LISTA', 'FALLIDA', 'EXPIRADA')),
    solicitada_en        timestamptz NOT NULL,
    lista_en             timestamptz,
    expira_en            timestamptz,
    llave                text,
    tamano_bytes         bigint CHECK (tamano_bytes IS NULL OR tamano_bytes >= 0),
    intentos             integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    siguiente_intento_en timestamptz NOT NULL,
    ultimo_error         text,
    CHECK ((estado = 'LISTA') = (llave IS NOT NULL AND expira_en IS NOT NULL))
);
CREATE UNIQUE INDEX exportaciones_titular_en_curso_idx
    ON exportaciones_titular (usuario_id) WHERE estado = 'PENDIENTE';
CREATE INDEX exportaciones_titular_pendientes_idx
    ON exportaciones_titular (siguiente_intento_en) WHERE estado = 'PENDIENTE';
CREATE INDEX exportaciones_titular_listas_idx
    ON exportaciones_titular (expira_en) WHERE estado = 'LISTA';

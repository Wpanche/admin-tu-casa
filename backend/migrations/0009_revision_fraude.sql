-- Fase 9: revisión de fraude con IA (README, 5.11 y 6.17). Habilitación por conjunto (solo
-- SUPER_ADMIN, sin relación con planes ni tarifas), revisiones con su costo y señales de
-- riesgo para el consejo y el auditor del mes.

-- Habilitación del módulo en un conjunto. Los parámetros del motor de reglas y estadística
-- tienen valores iniciales que el SUPER_ADMIN ajusta por conjunto.
CREATE TABLE habilitaciones_ia (
    conjunto_id            uuid PRIMARY KEY REFERENCES conjuntos (id),
    habilitada             boolean NOT NULL,
    habilitada_por_id      uuid NOT NULL REFERENCES usuarios (id),
    habilitada_en          timestamptz NOT NULL,
    motivo                 text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 3 AND 500),
    limite_mensual_usd     numeric(10, 2) NOT NULL CHECK (limite_mensual_usd > 0),
    frecuencia             text NOT NULL CHECK (frecuencia IN ('SEMANAL', 'MENSUAL')),
    -- Historial con el que se comparan los periodos (estadística).
    dias_historial         integer NOT NULL DEFAULT 180 CHECK (dias_historial BETWEEN 30 AND 1095),
    -- Veces la desviación estándar (y el promedio) que hacen atípico el gasto de una categoría.
    factor_desviacion      numeric(4, 2) NOT NULL DEFAULT 2.00
                           CHECK (factor_desviacion BETWEEN 1 AND 10),
    -- Qué tan cerca del umbral de unanimidad se considera "justo por debajo" (fraccionamiento).
    pct_bajo_umbral        integer NOT NULL DEFAULT 10 CHECK (pct_bajo_umbral BETWEEN 1 AND 50),
    -- Días desde su registro en que un proveedor se considera nuevo.
    dias_proveedor_nuevo   integer NOT NULL DEFAULT 60 CHECK (dias_proveedor_nuevo BETWEEN 1 AND 365),
    -- Repeticiones mínimas para anulaciones, exoneraciones o faltantes concentrados.
    min_repeticiones       integer NOT NULL DEFAULT 3 CHECK (min_repeticiones BETWEEN 2 AND 100),
    -- Porcentaje del total que concentra una persona para generar la señal.
    pct_concentracion      integer NOT NULL DEFAULT 50 CHECK (pct_concentracion BETWEEN 1 AND 100),
    -- Días que espera un pago aprobado su movimiento en el extracto.
    dias_sin_movimiento    integer NOT NULL DEFAULT 10 CHECK (dias_sin_movimiento BETWEEN 1 AND 90),
    -- Soportes que la IA lee como máximo en cada revisión (control de costo).
    max_documentos_ia      integer NOT NULL DEFAULT 20 CHECK (max_documentos_ia BETWEEN 0 AND 200),
    deshabilitada_en       timestamptz,
    deshabilitada_por_id   uuid REFERENCES usuarios (id),
    motivo_deshabilitacion text,
    actualizado_en         timestamptz NOT NULL,
    CHECK (habilitada = (deshabilitada_en IS NULL)),
    CHECK ((deshabilitada_en IS NULL) = (motivo_deshabilitacion IS NULL)),
    CHECK ((deshabilitada_en IS NULL) = (deshabilitada_por_id IS NULL))
);

-- Una revisión de un periodo. La tabla es también la cola del worker: toma las EN_COLA (y las
-- EN_PROCESO abandonadas) con FOR UPDATE SKIP LOCKED.
CREATE TABLE revisiones_ia (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    periodo_desde       date NOT NULL,
    periodo_hasta       date NOT NULL,
    estado              text NOT NULL CHECK (estado IN (
                            'EN_COLA', 'EN_PROCESO', 'COMPLETADA', 'FALLIDA')),
    -- La pidió el SUPER_ADMIN fuera del calendario.
    manual              boolean NOT NULL,
    solicitada_por_id   uuid REFERENCES usuarios (id),
    registros_revisados integer NOT NULL DEFAULT 0 CHECK (registros_revisados >= 0),
    documentos_leidos   integer NOT NULL DEFAULT 0 CHECK (documentos_leidos >= 0),
    tokens_entrada      bigint NOT NULL DEFAULT 0 CHECK (tokens_entrada >= 0),
    tokens_salida       bigint NOT NULL DEFAULT 0 CHECK (tokens_salida >= 0),
    costo_estimado_usd  numeric(12, 6) NOT NULL DEFAULT 0 CHECK (costo_estimado_usd >= 0),
    version_reglas      text,
    version_prompt      text,
    modelo              text,
    -- La IA se detuvo al llegar al límite mensual de costo.
    limite_alcanzado    boolean NOT NULL DEFAULT false,
    error               text,
    intentos            integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    encolada_en         timestamptz NOT NULL,
    iniciada_en         timestamptz,
    terminada_en        timestamptz,
    UNIQUE (id, conjunto_id),
    CHECK (periodo_hasta >= periodo_desde),
    CHECK (manual = (solicitada_por_id IS NOT NULL)),
    CHECK ((estado IN ('COMPLETADA', 'FALLIDA')) = (terminada_en IS NOT NULL)),
    CHECK (estado <> 'FALLIDA' OR error IS NOT NULL)
);
-- El calendario crea una sola revisión por periodo.
CREATE UNIQUE INDEX revisiones_ia_periodo_idx
    ON revisiones_ia (conjunto_id, periodo_desde, periodo_hasta) WHERE NOT manual;
-- Una sola revisión pendiente por conjunto.
CREATE UNIQUE INDEX revisiones_ia_pendiente_idx
    ON revisiones_ia (conjunto_id) WHERE estado IN ('EN_COLA', 'EN_PROCESO');
CREATE INDEX revisiones_ia_cola_idx ON revisiones_ia (encolada_en)
    WHERE estado IN ('EN_COLA', 'EN_PROCESO');
CREATE INDEX revisiones_ia_conjunto_idx ON revisiones_ia (conjunto_id, encolada_en DESC);

-- Señal de posible fraude. La revisa una persona: la descarta con motivo o la convierte en
-- hallazgo de auditoría.
CREATE TABLE senales_riesgo (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    revision_id     uuid NOT NULL,
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    numero          integer NOT NULL CHECK (numero > 0),
    tipo            text NOT NULL,
    origen          text NOT NULL CHECK (origen IN ('REGLA', 'ESTADISTICA', 'IA')),
    severidad       text NOT NULL CHECK (severidad IN ('BAJA', 'MEDIA', 'ALTA')),
    confianza       numeric(3, 2) NOT NULL CHECK (confianza BETWEEN 0 AND 1),
    explicacion     text NOT NULL CHECK (length(btrim(explicacion)) BETWEEN 1 AND 2000),
    -- Referencias a lo revisado: [{tipo, id}] (egresos, pagos, cobros, turnos de caja...).
    evidencias      jsonb NOT NULL CHECK (jsonb_array_length(evidencias) > 0),
    estado          text NOT NULL CHECK (estado IN (
                        'NUEVA', 'EN_REVISION', 'DESCARTADA', 'CONVERTIDA_EN_HALLAZGO')),
    creada_en       timestamptz NOT NULL,
    revisada_por_id uuid REFERENCES usuarios (id),
    revisada_en     timestamptz,
    motivo_descarte text,
    hallazgo_id     uuid,
    FOREIGN KEY (revision_id, conjunto_id) REFERENCES revisiones_ia (id, conjunto_id),
    FOREIGN KEY (hallazgo_id, conjunto_id) REFERENCES hallazgos_auditoria (id, conjunto_id),
    UNIQUE (conjunto_id, numero),
    CHECK ((estado = 'NUEVA') = (revisada_por_id IS NULL)),
    CHECK ((revisada_por_id IS NULL) = (revisada_en IS NULL)),
    CHECK ((estado = 'DESCARTADA') = (motivo_descarte IS NOT NULL)),
    CHECK (motivo_descarte IS NULL OR length(btrim(motivo_descarte)) >= 3),
    CHECK ((estado = 'CONVERTIDA_EN_HALLAZGO') = (hallazgo_id IS NOT NULL))
);
CREATE INDEX senales_conjunto_idx ON senales_riesgo (conjunto_id, creada_en DESC);
CREATE INDEX senales_revision_idx ON senales_riesgo (revision_id);

-- Una señal convertida la puede registrar el consejo (además del auditor y el revisor fiscal).
ALTER TABLE hallazgos_auditoria DROP CONSTRAINT hallazgos_auditoria_rol_autor_check;
ALTER TABLE hallazgos_auditoria ADD CONSTRAINT hallazgos_auditoria_rol_autor_check
    CHECK (rol_autor IN ('AUDITOR', 'REVISOR_FISCAL', 'CONSEJO'));

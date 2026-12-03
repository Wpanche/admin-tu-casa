-- Fase 7: transparencia, auditoría e informes. Egresos con aprobación del consejo, débitos del
-- extracto bancario, propietarios auditores (inscripción, sorteo, turnos, hallazgos), registro
-- de accesos a datos sensibles, alertas de control, exportación contable con mapeo PUC,
-- registro de facturas electrónicas e informes de transparencia.

-- -- Extracto bancario: también los débitos -------------------------------------------------

-- Hasta la Fase 6 solo se guardaban los créditos. Los débitos sirven para ligar egresos y para
-- alertar de salidas de dinero sin egreso aprobado. El valor sigue siendo positivo.
ALTER TABLE movimientos_bancarios
    ADD COLUMN naturaleza text NOT NULL DEFAULT 'CREDITO'
        CHECK (naturaleza IN ('CREDITO', 'DEBITO'));
CREATE INDEX movimientos_debitos_idx ON movimientos_bancarios (conjunto_id, fecha)
    WHERE naturaleza = 'DEBITO';

-- -- Egresos ------------------------------------------------------------------------------

ALTER TABLE contratos_proveedor ADD UNIQUE (id, conjunto_id);

CREATE TABLE configuracion_egresos (
    conjunto_id        uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Por encima de este valor el egreso exige la aprobación de todos los consejeros.
    umbral_unanimidad  bigint NOT NULL DEFAULT 5000000 CHECK (umbral_unanimidad > 0),
    dias_recordatorio  integer NOT NULL DEFAULT 3 CHECK (dias_recordatorio BETWEEN 1 AND 30),
    permite_urgentes   boolean NOT NULL DEFAULT true,
    tope_urgente       bigint NOT NULL DEFAULT 5000000 CHECK (tope_urgente > 0)
);
INSERT INTO configuracion_egresos (conjunto_id) SELECT id FROM conjuntos;

-- Categorías presupuestales de egreso (se crean y cambian con el motor de configuración).
CREATE TABLE categorias_egreso (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    nombre      text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 100),
    activa      boolean NOT NULL DEFAULT true,
    creada_en   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);
CREATE UNIQUE INDEX categorias_egreso_nombre_idx
    ON categorias_egreso (conjunto_id, lower(nombre)) WHERE activa;

-- Presupuesto anual de cada categoría.
CREATE TABLE presupuestos_egreso (
    categoria_id uuid NOT NULL,
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    anio         integer NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    valor        bigint NOT NULL CHECK (valor >= 0),
    PRIMARY KEY (categoria_id, anio),
    FOREIGN KEY (categoria_id, conjunto_id) REFERENCES categorias_egreso (id, conjunto_id)
);

-- Egreso del conjunto. No se borra: se anula con motivo.
CREATE TABLE egresos (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    anio                   integer NOT NULL,
    numero                 integer NOT NULL CHECK (numero > 0),
    fecha                  date NOT NULL,
    categoria_id           uuid NOT NULL,
    proveedor_id           uuid NOT NULL,
    contrato_id            uuid,
    descripcion            text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 1 AND 1000),
    valor                  bigint NOT NULL CHECK (valor > 0),
    medio_pago             text NOT NULL CHECK (medio_pago IN (
                               'TRANSFERENCIA', 'CHEQUE', 'EFECTIVO', 'CONSIGNACION',
                               'DEBITO_AUTOMATICO')),
    -- Factura o cuenta de cobro del proveedor (obligatoria).
    soporte_archivo_id     uuid NOT NULL,
    comprobante_archivo_id uuid,
    movimiento_bancario_id uuid,
    urgente                boolean NOT NULL DEFAULT false,
    motivo_urgencia        text,
    -- Regla y consejeros fijados al enviarlo a aprobación (o a ratificación si es urgente).
    regla_aprobacion       text CHECK (regla_aprobacion IN ('MAYORIA', 'UNANIMIDAD')),
    aprobadores_requeridos uuid[],
    -- Suma con los egresos al mismo proveedor de los 30 días anteriores, que decidió la regla.
    valor_acumulado        bigint,
    estado                 text NOT NULL CHECK (estado IN (
                               'BORRADOR', 'PENDIENTE_APROBACION', 'APROBADO', 'RECHAZADO',
                               'PAGADO', 'PENDIENTE_RATIFICACION', 'RATIFICADO',
                               'NO_RATIFICADO', 'ANULADO')),
    enviado_en             timestamptz,
    recordado_en           timestamptz,
    resuelto_en            timestamptz,
    fecha_pago             date,
    pagado_en              timestamptz,
    pagado_por_id          uuid REFERENCES usuarios (id),
    motivo_anulacion       text,
    anulado_en             timestamptz,
    anulado_por_id         uuid REFERENCES usuarios (id),
    registrado_por_id      uuid NOT NULL REFERENCES usuarios (id),
    registrado_en          timestamptz NOT NULL,
    actualizado_en         timestamptz NOT NULL,
    FOREIGN KEY (categoria_id, conjunto_id) REFERENCES categorias_egreso (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    FOREIGN KEY (contrato_id, conjunto_id) REFERENCES contratos_proveedor (id, conjunto_id),
    FOREIGN KEY (soporte_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (comprobante_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (movimiento_bancario_id, conjunto_id)
        REFERENCES movimientos_bancarios (id, conjunto_id),
    UNIQUE (conjunto_id, anio, numero),
    UNIQUE (id, conjunto_id),
    CHECK (urgente = (motivo_urgencia IS NOT NULL)),
    CHECK (motivo_urgencia IS NULL OR length(btrim(motivo_urgencia)) > 0),
    CHECK ((estado = 'ANULADO') = (anulado_en IS NOT NULL)),
    CHECK (estado <> 'ANULADO' OR length(btrim(motivo_anulacion)) > 0),
    CHECK ((estado = 'BORRADOR') = (enviado_en IS NULL)),
    CHECK ((enviado_en IS NULL) = (regla_aprobacion IS NULL)),
    CHECK ((enviado_en IS NULL) = (aprobadores_requeridos IS NULL)),
    CHECK ((pagado_en IS NULL) = (fecha_pago IS NULL)),
    -- Un egreso pagado tiene comprobante; uno urgente se paga antes de ratificarse.
    CHECK (pagado_en IS NULL OR comprobante_archivo_id IS NOT NULL),
    CHECK (estado NOT IN ('PAGADO', 'PENDIENTE_RATIFICACION', 'RATIFICADO', 'NO_RATIFICADO')
           OR pagado_en IS NOT NULL),
    CHECK (estado NOT IN ('PENDIENTE_RATIFICACION', 'RATIFICADO', 'NO_RATIFICADO') OR urgente)
);
CREATE INDEX egresos_conjunto_idx ON egresos (conjunto_id, fecha DESC);
CREATE INDEX egresos_proveedor_idx ON egresos (conjunto_id, proveedor_id, fecha);
CREATE INDEX egresos_pendientes_idx ON egresos (enviado_en)
    WHERE estado IN ('PENDIENTE_APROBACION', 'PENDIENTE_RATIFICACION');
-- Un débito del extracto respalda a un solo egreso vigente.
CREATE UNIQUE INDEX egresos_movimiento_idx ON egresos (movimiento_bancario_id)
    WHERE movimiento_bancario_id IS NOT NULL AND estado <> 'ANULADO';

ALTER TABLE movimientos_fondo
    ADD FOREIGN KEY (egreso_id, conjunto_id) REFERENCES egresos (id, conjunto_id);

-- Voto de un consejero sobre un egreso (aprobación, o ratificación si es urgente).
CREATE TABLE aprobaciones_egreso (
    egreso_id    uuid NOT NULL,
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    consejero_id uuid NOT NULL REFERENCES usuarios (id),
    decision     text NOT NULL CHECK (decision IN ('APROBAR', 'RECHAZAR')),
    comentario   text CHECK (length(comentario) <= 1000),
    fecha        timestamptz NOT NULL,
    PRIMARY KEY (egreso_id, consejero_id),
    FOREIGN KEY (egreso_id, conjunto_id) REFERENCES egresos (id, conjunto_id)
);

-- -- Propietarios auditores ---------------------------------------------------------------

CREATE TABLE configuracion_auditoria (
    conjunto_id             uuid PRIMARY KEY REFERENCES conjuntos (id),
    auditores_por_mes       integer NOT NULL DEFAULT 1 CHECK (auditores_por_mes BETWEEN 1 AND 5),
    dias_aceptar            integer NOT NULL DEFAULT 2 CHECK (dias_aceptar BETWEEN 1 AND 10),
    dias_cierre             integer NOT NULL DEFAULT 15 CHECK (dias_cierre BETWEEN 1 AND 60),
    dias_respuesta_hallazgo integer NOT NULL DEFAULT 15
                            CHECK (dias_respuesta_hallazgo BETWEEN 1 AND 60),
    excluir_en_mora         boolean NOT NULL DEFAULT false,
    -- Una exoneración de parqueadero por encima de este valor genera alerta (sin valor, no).
    umbral_exoneracion      bigint CHECK (umbral_exoneracion > 0),
    -- Días sin movimiento bancario tras los que un pago aprobado genera alerta.
    dias_respaldo_pagos     integer NOT NULL DEFAULT 30 CHECK (dias_respaldo_pagos BETWEEN 1 AND 90),
    -- Días para ligar un débito del extracto a su egreso antes de que genere alerta.
    dias_ligar_debitos      integer NOT NULL DEFAULT 5 CHECK (dias_ligar_debitos BETWEEN 1 AND 60)
);
INSERT INTO configuracion_auditoria (conjunto_id) SELECT id FROM conjuntos;

-- Lista de disponibilidad: propietarios que se ofrecen para auditar.
CREATE TABLE inscripciones_auditoria (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    usuario_id  uuid NOT NULL REFERENCES usuarios (id),
    unidad_id   uuid NOT NULL,
    inscrita_en timestamptz NOT NULL,
    activa      boolean NOT NULL DEFAULT true,
    retirada_en timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (activa = (retirada_en IS NULL))
);
CREATE UNIQUE INDEX inscripciones_activa_idx
    ON inscripciones_auditoria (conjunto_id, usuario_id) WHERE activa;

-- Turno de un auditor sorteado para un mes. Cada sorteo (también el de reemplazo) registra su
-- semilla y la lista ordenada de candidatos, para que cualquiera pueda reproducirlo.
CREATE TABLE turnos_auditoria (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    periodo         text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    auditor_id      uuid NOT NULL REFERENCES usuarios (id),
    unidad_id       uuid NOT NULL,
    sorteo_semilla  text NOT NULL CHECK (sorteo_semilla ~ '^[0-9a-f]{64}$'),
    candidatos      jsonb NOT NULL,
    estado          text NOT NULL CHECK (estado IN (
                        'ASIGNADO', 'ACEPTADO', 'DECLINADO', 'CERRADO', 'SIN_CIERRE')),
    sorteado_en     timestamptz NOT NULL,
    acepta_antes_de timestamptz NOT NULL,
    inicio          date NOT NULL,
    fin             date NOT NULL,
    fin_cierre      date NOT NULL,
    aceptado_en     timestamptz,
    declinado_en    timestamptz,
    membresia_id    uuid REFERENCES membresias (id),
    informe_cierre  text CHECK (length(informe_cierre) <= 5000),
    cerrado_en      timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK (fin >= inicio AND fin_cierre >= fin),
    CHECK ((estado = 'DECLINADO') = (declinado_en IS NOT NULL)),
    CHECK ((aceptado_en IS NULL) = (membresia_id IS NULL)),
    CHECK (estado NOT IN ('ACEPTADO', 'CERRADO', 'SIN_CIERRE') OR aceptado_en IS NOT NULL),
    CHECK ((estado = 'CERRADO') = (cerrado_en IS NOT NULL)),
    CHECK ((cerrado_en IS NULL) = (informe_cierre IS NULL))
);
CREATE UNIQUE INDEX turnos_auditor_periodo_idx
    ON turnos_auditoria (conjunto_id, periodo, auditor_id) WHERE estado <> 'DECLINADO';
CREATE INDEX turnos_auditoria_conjunto_idx ON turnos_auditoria (conjunto_id, periodo DESC);

-- Hallazgo de un auditor o del revisor fiscal.
CREATE TABLE hallazgos_auditoria (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id              uuid NOT NULL REFERENCES conjuntos (id),
    numero                   integer NOT NULL CHECK (numero > 0),
    autor_id                 uuid NOT NULL REFERENCES usuarios (id),
    rol_autor                text NOT NULL CHECK (rol_autor IN ('AUDITOR', 'REVISOR_FISCAL')),
    turno_id                 uuid,
    titulo                   text NOT NULL CHECK (length(btrim(titulo)) BETWEEN 1 AND 150),
    descripcion              text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 1 AND 5000),
    -- Referencias a lo revisado: [{tipo, id}] (pagos, egresos, movimientos, cobros...).
    evidencias               jsonb NOT NULL DEFAULT '[]',
    severidad                text NOT NULL CHECK (severidad IN ('OBSERVACION', 'ALERTA', 'CRITICO')),
    estado                   text NOT NULL CHECK (estado IN ('ABIERTO', 'RESPONDIDO', 'CERRADO')),
    fecha_limite_respuesta   date NOT NULL,
    respondido_en            timestamptz,
    publicado_a_propietarios boolean NOT NULL DEFAULT false,
    publicado_en             timestamptz,
    cerrado_en               timestamptz,
    creado_en                timestamptz NOT NULL,
    FOREIGN KEY (turno_id, conjunto_id) REFERENCES turnos_auditoria (id, conjunto_id),
    UNIQUE (conjunto_id, numero),
    UNIQUE (id, conjunto_id),
    CHECK (publicado_a_propietarios = (publicado_en IS NOT NULL)),
    CHECK ((estado = 'CERRADO') = (cerrado_en IS NOT NULL))
);
CREATE INDEX hallazgos_conjunto_idx ON hallazgos_auditoria (conjunto_id, creado_en DESC);

CREATE TABLE respuestas_hallazgo (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    hallazgo_id        uuid NOT NULL,
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    autor_id           uuid NOT NULL REFERENCES usuarios (id),
    rol_autor          text NOT NULL,
    mensaje            text NOT NULL CHECK (length(btrim(mensaje)) BETWEEN 1 AND 5000),
    adjunto_archivo_id uuid,
    fecha              timestamptz NOT NULL,
    FOREIGN KEY (hallazgo_id, conjunto_id) REFERENCES hallazgos_auditoria (id, conjunto_id),
    FOREIGN KEY (adjunto_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX respuestas_hallazgo_idx ON respuestas_hallazgo (hallazgo_id, fecha);

-- Control del control: cada consulta de datos financieros de una unidad hecha por un
-- consejero, auditor o revisor fiscal. Solo inserción.
CREATE TABLE accesos_datos_sensibles (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    usuario_id  uuid NOT NULL REFERENCES usuarios (id),
    rol         text NOT NULL,
    recurso     text NOT NULL,
    entidad_id  uuid NOT NULL,
    fecha       timestamptz NOT NULL
);
CREATE INDEX accesos_sensibles_idx ON accesos_datos_sensibles (conjunto_id, fecha DESC);
CREATE FUNCTION accesos_sensibles_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'accesos_datos_sensibles es de solo inserción';
END;
$$;
CREATE TRIGGER accesos_sensibles_solo_insercion
    BEFORE UPDATE OR DELETE ON accesos_datos_sensibles
    FOR EACH ROW EXECUTE FUNCTION accesos_sensibles_inmutables();

-- Alertas automáticas para auditores y consejo. Una por hecho (tipo y entidad).
CREATE TABLE alertas_control (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    tipo        text NOT NULL CHECK (tipo IN (
                    'PAGO_SIN_RESPALDO', 'SOPORTE_DUPLICADO', 'EXONERACION_ALTA',
                    'DIFERENCIA_CAJA', 'CAMBIO_CONFIGURACION', 'DEBITO_SIN_EGRESO',
                    'EGRESO_NO_RATIFICADO')),
    entidad_id  uuid NOT NULL,
    descripcion text NOT NULL,
    valor       bigint,
    fecha       date NOT NULL,
    creada_en   timestamptz NOT NULL,
    UNIQUE (conjunto_id, tipo, entidad_id)
);
CREATE INDEX alertas_conjunto_idx ON alertas_control (conjunto_id, creada_en DESC);

-- -- Contabilidad -------------------------------------------------------------------------

CREATE TABLE configuracion_contable (
    conjunto_id                    uuid PRIMARY KEY REFERENCES conjuntos (id),
    formato_exportacion            text NOT NULL DEFAULT 'CSV_GENERICO' CHECK (
                                       formato_exportacion IN (
                                           'SIIGO', 'WORLD_OFFICE', 'HELISA', 'CSV_GENERICO')),
    -- Facturación electrónica de ingresos gravados: solo con el concepto tributario adjunto.
    facturacion_electronica        boolean NOT NULL DEFAULT false,
    concepto_tributario_documento_id uuid,
    porcentaje_iva                 numeric(5, 2) CHECK (porcentaje_iva BETWEEN 0 AND 100),
    -- Ingresos que el concepto declara gravados.
    gravar_parqueadero             boolean NOT NULL DEFAULT false,
    gravar_zonas_comunes           boolean NOT NULL DEFAULT false,
    -- Desde cuándo se registran facturas: lo anterior a la activación no se factura.
    facturacion_desde              timestamptz,
    -- Códigos que el software del contador asigna a cada tipo de comprobante y, en
    -- World Office, el código de la empresa. Se exigen al exportar en esos formatos.
    comprobante_causacion          text CHECK (comprobante_causacion ~ '^[A-Za-z0-9-]{1,10}$'),
    comprobante_recaudo            text CHECK (comprobante_recaudo ~ '^[A-Za-z0-9-]{1,10}$'),
    comprobante_egreso             text CHECK (comprobante_egreso ~ '^[A-Za-z0-9-]{1,10}$'),
    empresa_software               text CHECK (length(btrim(empresa_software)) BETWEEN 1 AND 20),
    FOREIGN KEY (concepto_tributario_documento_id, conjunto_id)
        REFERENCES documentos (id, conjunto_id),
    CHECK (NOT facturacion_electronica
           OR (concepto_tributario_documento_id IS NOT NULL AND porcentaje_iva IS NOT NULL
               AND facturacion_desde IS NOT NULL))
);
INSERT INTO configuracion_contable (conjunto_id) SELECT id FROM conjuntos;

-- Cuenta del PUC de cada concepto, categoría, canal, fondo o cuenta base del conjunto.
CREATE TABLE mapeos_contables (
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    origen       text NOT NULL CHECK (origen IN (
                     'CONCEPTO_COBRO', 'CATEGORIA_EGRESO', 'CANAL_RECAUDO', 'FONDO',
                     'CUENTA_BASE')),
    -- Id del concepto o de la categoría; nombre del canal, del fondo o de la cuenta base.
    origen_clave text NOT NULL CHECK (length(origen_clave) BETWEEN 1 AND 60),
    cuenta_puc   text NOT NULL CHECK (cuenta_puc ~ '^[0-9]{4,10}$'),
    centro_costo text CHECK (length(centro_costo) BETWEEN 1 AND 20),
    PRIMARY KEY (conjunto_id, origen, origen_clave)
);

-- Exportación mensual para el software del contador. Inmutable.
CREATE TABLE exportaciones_contables (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    periodo        text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    formato        text NOT NULL CHECK (formato IN (
                       'SIIGO', 'WORLD_OFFICE', 'HELISA', 'CSV_GENERICO')),
    archivo_id     uuid NOT NULL,
    hash_sha256    text NOT NULL CHECK (hash_sha256 ~ '^[0-9a-f]{64}$'),
    registros      integer NOT NULL CHECK (registros >= 0),
    generada_por_id uuid NOT NULL REFERENCES usuarios (id),
    generada_en    timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX exportaciones_conjunto_idx ON exportaciones_contables (conjunto_id, generada_en DESC);
CREATE FUNCTION exportaciones_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'exportaciones_contables es de solo inserción';
END;
$$;
CREATE TRIGGER exportaciones_solo_insercion
    BEFORE UPDATE OR DELETE ON exportaciones_contables
    FOR EACH ROW EXECUTE FUNCTION exportaciones_inmutables();

-- Factura electrónica de un ingreso gravado. Se registra con la facturación activa y queda
-- PENDIENTE hasta que exista la integración con el proveedor tecnológico.
CREATE TABLE facturas_electronicas (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid NOT NULL REFERENCES conjuntos (id),
    origen                text NOT NULL CHECK (origen IN (
                              'COBRO_PARQUEADERO', 'RESERVA_ZONA', 'OTRO_INGRESO_GRAVADO')),
    origen_id             uuid NOT NULL,
    -- Nombre, documento y correo del adquiriente; consumidor final si no los da.
    adquiriente           jsonb NOT NULL,
    base                  bigint NOT NULL CHECK (base >= 0),
    iva                   bigint NOT NULL CHECK (iva >= 0),
    total                 bigint NOT NULL CHECK (total = base + iva),
    porcentaje_iva        numeric(5, 2) NOT NULL,
    proveedor_tecnologico text,
    cufe                  text,
    estado                text NOT NULL CHECK (estado IN (
                              'PENDIENTE', 'ENVIADA', 'ACEPTADA', 'RECHAZADA')),
    respuesta             jsonb,
    creada_en             timestamptz NOT NULL,
    UNIQUE (conjunto_id, origen, origen_id)
);
CREATE INDEX facturas_pendientes_idx ON facturas_electronicas (conjunto_id, creada_en)
    WHERE estado = 'PENDIENTE';

-- -- Informes de transparencia ------------------------------------------------------------

-- Informe mensual o anual con cifras agregadas (sin datos personales). El PDF es un documento
-- generado inmutable; un periodo se publica una sola vez.
CREATE TABLE informes_transparencia (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    tipo                   text NOT NULL CHECK (tipo IN ('MENSUAL', 'ANUAL_ASAMBLEA')),
    periodo                text NOT NULL CHECK (periodo ~ '^[0-9]{4}(-(0[1-9]|1[0-2]))?$'),
    datos                  jsonb NOT NULL,
    publicado_en           timestamptz NOT NULL,
    enviado_a_propietarios boolean NOT NULL DEFAULT false,
    UNIQUE (conjunto_id, tipo, periodo),
    UNIQUE (id, conjunto_id),
    CHECK ((tipo = 'MENSUAL') = (length(periodo) = 7))
);
CREATE FUNCTION informes_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR NEW.datos IS DISTINCT FROM OLD.datos
       OR NEW.periodo IS DISTINCT FROM OLD.periodo OR NEW.tipo IS DISTINCT FROM OLD.tipo THEN
        RAISE EXCEPTION 'un informe de transparencia publicado no se modifica';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER informes_transparencia_inmutables
    BEFORE UPDATE OR DELETE ON informes_transparencia
    FOR EACH ROW EXECUTE FUNCTION informes_inmutables();

-- -- Configuración por defecto de los conjuntos nuevos ------------------------------------

CREATE FUNCTION crear_configuracion_transparencia() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_egresos (conjunto_id) VALUES (NEW.id);
    INSERT INTO configuracion_auditoria (conjunto_id) VALUES (NEW.id);
    INSERT INTO configuracion_contable (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_transparencia
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_transparencia();


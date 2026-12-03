-- Fase 6: zonas comunes y reservas, comunicados, PQRS, convivencia (sanciones con debido
-- proceso), proveedores, contratos, pólizas y mantenimientos.

-- El índice de exclusión de reservas compara el id de la zona (igualdad) junto con el rango.
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Zonas comunes del conjunto (se crean y cambian con el motor de configuración).
CREATE TABLE zonas_comunes (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    nombre              text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 80),
    descripcion         text CHECK (length(descripcion) <= 1000),
    capacidad           integer NOT NULL CHECK (capacidad BETWEEN 1 AND 10000),
    valor_alquiler      bigint NOT NULL DEFAULT 0 CHECK (valor_alquiler >= 0),
    requiere_aprobacion boolean NOT NULL,
    bloquear_si_en_mora boolean NOT NULL,
    horario_apertura    time NOT NULL,
    horario_cierre      time NOT NULL,
    -- Duración máxima de una reserva y anticipación máxima con que se puede reservar.
    max_horas           integer NOT NULL CHECK (max_horas BETWEEN 1 AND 24),
    anticipacion_dias   integer NOT NULL CHECK (anticipacion_dias BETWEEN 1 AND 365),
    activa              boolean NOT NULL DEFAULT true,
    creada_en           timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id),
    CHECK (horario_cierre > horario_apertura)
);
CREATE UNIQUE INDEX zonas_nombre_idx ON zonas_comunes (conjunto_id, lower(nombre)) WHERE activa;

-- Reserva de una zona. Dos reservas activas de la misma zona nunca se cruzan.
CREATE TABLE reservas_zona (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    zona_comun_id     uuid NOT NULL,
    unidad_id         uuid NOT NULL,
    solicitante_id    uuid NOT NULL REFERENCES usuarios (id),
    fecha_reserva     date NOT NULL,
    hora_inicio       time NOT NULL,
    hora_fin          time NOT NULL,
    asistentes        integer NOT NULL CHECK (asistentes > 0),
    observaciones     text CHECK (length(observaciones) <= 1000),
    valor             bigint NOT NULL CHECK (valor >= 0),
    estado            text NOT NULL CHECK (estado IN (
                          'PENDIENTE_PAGO', 'CONFIRMADA', 'RECHAZADA', 'CANCELADA')),
    acepto_reglamento boolean NOT NULL CHECK (acepto_reglamento),
    resuelta_por_id   uuid REFERENCES usuarios (id),
    motivo            text,
    creada_en         timestamptz NOT NULL DEFAULT now(),
    actualizada_en    timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (zona_comun_id, conjunto_id) REFERENCES zonas_comunes (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (hora_fin > hora_inicio),
    CHECK (estado NOT IN ('RECHAZADA', 'CANCELADA') OR length(btrim(motivo)) > 0),
    EXCLUDE USING gist (
        zona_comun_id WITH =,
        tsrange(fecha_reserva + hora_inicio, fecha_reserva + hora_fin) WITH &&
    ) WHERE (estado IN ('PENDIENTE_PAGO', 'CONFIRMADA'))
);
CREATE INDEX reservas_zona_fecha_idx ON reservas_zona (conjunto_id, fecha_reserva);
CREATE INDEX reservas_unidad_idx ON reservas_zona (unidad_id, fecha_reserva DESC);

-- Muro de comunicados de la administración.
CREATE TABLE comunicados (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    autor_id          uuid NOT NULL REFERENCES usuarios (id),
    titulo            text NOT NULL CHECK (length(btrim(titulo)) BETWEEN 1 AND 150),
    contenido         text NOT NULL CHECK (length(btrim(contenido)) BETWEEN 1 AND 20000),
    categoria         text NOT NULL CHECK (categoria IN (
                          'GENERAL', 'MANTENIMIENTO', 'SEGURIDAD', 'ASAMBLEA')),
    adjunto_archivo_id uuid,
    fijado            boolean NOT NULL DEFAULT false,
    publicado_en      timestamptz NOT NULL,
    editado_en        timestamptz,
    retirado_en       timestamptz,
    FOREIGN KEY (adjunto_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX comunicados_muro_idx ON comunicados (conjunto_id, fijado DESC, publicado_en DESC)
    WHERE retirado_en IS NULL;

-- PQRS con radicado consecutivo por conjunto y año.
CREATE TABLE pqrs (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id          uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id            uuid NOT NULL,
    creado_por_id        uuid NOT NULL REFERENCES usuarios (id),
    anio                 integer NOT NULL,
    numero               integer NOT NULL CHECK (numero > 0),
    tipo                 text NOT NULL CHECK (tipo IN ('PETICION', 'QUEJA', 'RECLAMO', 'SUGERENCIA')),
    asunto               text NOT NULL CHECK (length(btrim(asunto)) BETWEEN 1 AND 150),
    descripcion          text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 1 AND 5000),
    evidencia_archivo_id uuid,
    estado               text NOT NULL CHECK (estado IN ('ABIERTO', 'EN_PROCESO', 'RESUELTO', 'CERRADO')),
    creado_en            timestamptz NOT NULL,
    actualizado_en       timestamptz NOT NULL,
    resuelto_en          timestamptz,
    cerrado_en           timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (evidencia_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (conjunto_id, anio, numero),
    UNIQUE (id, conjunto_id),
    CHECK (estado <> 'CERRADO' OR cerrado_en IS NOT NULL)
);
CREATE INDEX pqrs_conjunto_idx ON pqrs (conjunto_id, estado, creado_en DESC);
CREATE INDEX pqrs_unidad_idx ON pqrs (unidad_id, creado_en DESC);

CREATE TABLE pqrs_mensajes (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pqrs_id              uuid NOT NULL REFERENCES pqrs (id),
    autor_id             uuid NOT NULL REFERENCES usuarios (id),
    mensaje              text NOT NULL CHECK (length(btrim(mensaje)) BETWEEN 1 AND 5000),
    adjunto_archivo_id   uuid REFERENCES archivos (id),
    -- Escrito por la administración (no por un residente de la unidad).
    de_administracion    boolean NOT NULL,
    es_respuesta_oficial boolean NOT NULL DEFAULT false,
    creado_en            timestamptz NOT NULL,
    CHECK (de_administracion OR NOT es_respuesta_oficial)
);
CREATE INDEX pqrs_mensajes_idx ON pqrs_mensajes (pqrs_id, creado_en);

-- Parámetros de convivencia del conjunto (se cambian con el motor de configuración).
CREATE TABLE configuracion_convivencia (
    conjunto_id    uuid PRIMARY KEY REFERENCES conjuntos (id),
    dias_descargos integer NOT NULL DEFAULT 5 CHECK (dias_descargos BETWEEN 1 AND 30),
    dias_recurso   integer NOT NULL DEFAULT 5 CHECK (dias_recurso BETWEEN 1 AND 30)
);
INSERT INTO configuracion_convivencia (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_convivencia() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_convivencia (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_convivencia
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_convivencia();

-- Conductas sancionables tipificadas en el reglamento o en el manual de convivencia.
CREATE TABLE conductas_sancionables (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    nombre         text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 150),
    articulo       text NOT NULL CHECK (length(btrim(articulo)) BETWEEN 1 AND 150),
    organo_decisor text NOT NULL CHECK (organo_decisor IN ('CONSEJO', 'ASAMBLEA')),
    valor_multa    bigint NOT NULL CHECK (valor_multa >= 0),
    activa         boolean NOT NULL DEFAULT true,
    creada_en      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);
CREATE UNIQUE INDEX conductas_nombre_idx ON conductas_sancionables (conjunto_id, lower(nombre))
    WHERE activa;

-- Proceso de sanción (Art. 59 Ley 675). La multa solo pasa a la cuenta de cobro en firme.
CREATE TABLE procesos_sancion (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid NOT NULL REFERENCES conjuntos (id),
    anio                  integer NOT NULL,
    numero                integer NOT NULL CHECK (numero > 0),
    unidad_id             uuid NOT NULL,
    conducta_id           uuid NOT NULL,
    -- Copia de la conducta al abrir el proceso (no cambia si luego se edita la conducta).
    conducta              text NOT NULL,
    articulo              text NOT NULL,
    organo_decisor        text NOT NULL CHECK (organo_decisor IN ('CONSEJO', 'ASAMBLEA')),
    hechos                text NOT NULL CHECK (length(btrim(hechos)) BETWEEN 1 AND 5000),
    origen                text NOT NULL CHECK (origen IN ('PQRS', 'MINUTA', 'ADMIN')),
    pqrs_id               uuid,
    estado                text NOT NULL CHECK (estado IN (
                              'ABIERTO', 'CITADO_A_DESCARGOS', 'EN_DECISION', 'SANCIONADO',
                              'ARCHIVADO', 'EN_RECURSO', 'EN_FIRME')),
    plazo_descargos       date,
    plazo_recurso         date,
    -- Ronda de votación del consejo en curso (decisión o recurso) y consejeros que votan.
    ronda                 text CHECK (ronda IN ('DECISION', 'RECURSO')),
    consejeros_requeridos uuid[] NOT NULL DEFAULT '{}',
    valor_multa           bigint CHECK (valor_multa >= 0),
    en_firme_en           timestamptz,
    cuenta_cobro_id       uuid REFERENCES cuentas_cobro (id),
    abierto_por_id        uuid NOT NULL REFERENCES usuarios (id),
    abierto_en            timestamptz NOT NULL,
    actualizado_en        timestamptz NOT NULL,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (conducta_id, conjunto_id) REFERENCES conductas_sancionables (id, conjunto_id),
    FOREIGN KEY (pqrs_id, conjunto_id) REFERENCES pqrs (id, conjunto_id),
    UNIQUE (conjunto_id, anio, numero),
    UNIQUE (id, conjunto_id),
    CHECK ((origen = 'PQRS') = (pqrs_id IS NOT NULL)),
    CHECK ((estado = 'EN_FIRME') = (en_firme_en IS NOT NULL)),
    CHECK (cuenta_cobro_id IS NULL OR estado = 'EN_FIRME')
);
CREATE INDEX procesos_sancion_idx ON procesos_sancion (conjunto_id, estado, abierto_en DESC);
CREATE INDEX procesos_sancion_unidad_idx ON procesos_sancion (unidad_id);
CREATE INDEX procesos_multas_pendientes_idx ON procesos_sancion (conjunto_id)
    WHERE estado = 'EN_FIRME' AND valor_multa > 0 AND cuenta_cobro_id IS NULL;

-- Expediente: cada actuación del proceso, en orden. La citación y las decisiones tienen su PDF
-- en documentos_generados con la actuación como entidad.
CREATE TABLE actuaciones_sancion (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proceso_id         uuid NOT NULL REFERENCES procesos_sancion (id),
    tipo               text NOT NULL CHECK (tipo IN (
                           'APERTURA', 'CITACION', 'DESCARGOS', 'PRUEBA', 'DECISION', 'RECURSO',
                           'DECISION_RECURSO', 'ARCHIVO', 'FIRMEZA')),
    autor_id           uuid REFERENCES usuarios (id),
    texto              text NOT NULL CHECK (length(btrim(texto)) BETWEEN 1 AND 5000),
    adjunto_archivo_id uuid REFERENCES archivos (id),
    acta_documento_id  uuid REFERENCES documentos (id),
    fecha              timestamptz NOT NULL
);
CREATE INDEX actuaciones_sancion_idx ON actuaciones_sancion (proceso_id, fecha);

-- Votos de los consejeros en la decisión o en el recurso.
CREATE TABLE votos_sancion (
    proceso_id   uuid NOT NULL REFERENCES procesos_sancion (id),
    ronda        text NOT NULL CHECK (ronda IN ('DECISION', 'RECURSO')),
    consejero_id uuid NOT NULL REFERENCES usuarios (id),
    -- SANCIONAR / CONFIRMAR o ARCHIVAR / REVOCAR, según la ronda.
    a_favor      boolean NOT NULL,
    comentario   text CHECK (length(comentario) <= 2000),
    votado_en    timestamptz NOT NULL,
    PRIMARY KEY (proceso_id, ronda, consejero_id)
);

-- La multa en firme entra a la cuenta de cobro como un renglón propio.
ALTER TABLE cuenta_cobro_items
    ADD COLUMN proceso_sancion_id uuid UNIQUE REFERENCES procesos_sancion (id),
    DROP CONSTRAINT cuenta_cobro_items_check,
    ADD CONSTRAINT cuenta_cobro_items_origen
        CHECK (num_nonnulls(concepto_cobro_id, cobro_parqueadero_id, proceso_sancion_id) = 1);

ALTER TABLE documentos_generados DROP CONSTRAINT documentos_generados_tipo_check,
    ADD CONSTRAINT documentos_generados_tipo_check CHECK (tipo IN (
        'CUENTA_COBRO', 'RECIBO_PAGO', 'FACTURA_SUSCRIPCION', 'PAZ_Y_SALVO',
        'CERTIFICADO_DEUDA', 'CITACION_DESCARGOS', 'DECISION_SANCION',
        'INFORME_TRANSPARENCIA', 'INFORME_RECAUDO'));

-- Proveedores del conjunto (los usan contratos, mantenimientos y, en la Fase 7, egresos).
CREATE TABLE proveedores (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    nombre      text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 150),
    nit         text NOT NULL CHECK (nit ~ '^[0-9]{5,15}(-[0-9])?$'),
    contacto    text CHECK (length(contacto) <= 300),
    activo      boolean NOT NULL DEFAULT true,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);
CREATE UNIQUE INDEX proveedores_nit_idx ON proveedores (conjunto_id, nit);

CREATE TABLE contratos_proveedor (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    proveedor_id           uuid NOT NULL,
    objeto                 text NOT NULL CHECK (length(btrim(objeto)) BETWEEN 1 AND 500),
    valor_mensual          bigint CHECK (valor_mensual >= 0),
    inicio                 date NOT NULL,
    fin                    date NOT NULL,
    renovacion_automatica  boolean NOT NULL,
    documento_archivo_id   uuid NOT NULL,
    dias_alerta            integer NOT NULL CHECK (dias_alerta BETWEEN 1 AND 365),
    alerta_enviada_en      timestamptz,
    terminado_en           timestamptz,
    creado_en              timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    FOREIGN KEY (documento_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK (fin >= inicio)
);
CREATE INDEX contratos_fin_idx ON contratos_proveedor (fin) WHERE terminado_en IS NULL;

CREATE TABLE polizas (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id          uuid NOT NULL REFERENCES conjuntos (id),
    tipo                 text NOT NULL CHECK (tipo IN (
                             'AREAS_COMUNES', 'RESPONSABILIDAD_CIVIL', 'MANEJO', 'OTRA')),
    aseguradora          text NOT NULL CHECK (length(btrim(aseguradora)) BETWEEN 1 AND 150),
    numero               text NOT NULL CHECK (length(btrim(numero)) BETWEEN 1 AND 80),
    valor_asegurado      bigint NOT NULL CHECK (valor_asegurado > 0),
    inicio               date NOT NULL,
    vence                date NOT NULL,
    documento_archivo_id uuid NOT NULL,
    -- Último umbral de alerta enviado (60, 30, 7 o 0 al vencer).
    ultima_alerta_dias   integer,
    creada_en            timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (documento_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (conjunto_id, aseguradora, numero),
    CHECK (vence > inicio)
);
CREATE INDEX polizas_vence_idx ON polizas (vence);

CREATE TABLE activos_mantenimiento (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    nombre                 text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 150),
    tipo                   text NOT NULL CHECK (length(btrim(tipo)) BETWEEN 1 AND 80),
    ubicacion              text CHECK (length(ubicacion) <= 150),
    requiere_certificacion boolean NOT NULL,
    activo                 boolean NOT NULL DEFAULT true,
    creado_en              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id)
);

CREATE TABLE planes_mantenimiento (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    activo_id          uuid NOT NULL,
    actividad          text NOT NULL CHECK (length(btrim(actividad)) BETWEEN 1 AND 300),
    frecuencia_dias    integer NOT NULL CHECK (frecuencia_dias BETWEEN 1 AND 3650),
    proveedor_id       uuid,
    proxima_fecha      date NOT NULL,
    dias_alerta        integer NOT NULL CHECK (dias_alerta BETWEEN 1 AND 365),
    -- Fecha programada para la que ya se avisó (al ADMIN antes y al consejo si se venció).
    alerta_admin_para  date,
    alerta_consejo_para date,
    activo             boolean NOT NULL DEFAULT true,
    creado_en          timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (activo_id, conjunto_id) REFERENCES activos_mantenimiento (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    UNIQUE (id, conjunto_id)
);
CREATE INDEX planes_proxima_idx ON planes_mantenimiento (proxima_fecha) WHERE activo;

CREATE TABLE ejecuciones_mantenimiento (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    plan_id                uuid NOT NULL,
    fecha                  date NOT NULL,
    proveedor_id           uuid,
    observaciones          text CHECK (length(observaciones) <= 2000),
    soporte_archivo_id     uuid,
    certificado_archivo_id uuid,
    certificado_vence      date,
    registrado_por_id      uuid NOT NULL REFERENCES usuarios (id),
    registrado_en          timestamptz NOT NULL,
    FOREIGN KEY (plan_id, conjunto_id) REFERENCES planes_mantenimiento (id, conjunto_id),
    FOREIGN KEY (proveedor_id, conjunto_id) REFERENCES proveedores (id, conjunto_id),
    FOREIGN KEY (soporte_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    FOREIGN KEY (certificado_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK ((certificado_archivo_id IS NULL) = (certificado_vence IS NULL))
);
CREATE INDEX ejecuciones_plan_idx ON ejecuciones_mantenimiento (plan_id, fecha DESC);

-- Fase 3: portería y control de acceso. Configuración de portería, visitas con QR y
-- código corto, registros de acceso, correspondencia, minuta, trasteos, llamadas de
-- portería y suscripciones de notificaciones push.

-- Parámetros de portería de cada conjunto (se cambian con el motor de configuración).
-- Los valores por defecto son los del reglamento de tuCasa (README, sección 6.6); los
-- horarios de trasteo no tienen valor por defecto: mientras el conjunto no los defina,
-- no se reciben solicitudes de trasteo.
CREATE TABLE configuracion_porteria (
    conjunto_id                 uuid PRIMARY KEY REFERENCES conjuntos (id),
    minutos_espera_aprobacion   integer NOT NULL DEFAULT 3
                                CHECK (minutos_espera_aprobacion BETWEEN 1 AND 30),
    meses_retencion_visitantes  integer NOT NULL DEFAULT 12
                                CHECK (meses_retencion_visitantes BETWEEN 1 AND 120),
    trasteo_requiere_aprobacion boolean NOT NULL DEFAULT true,
    -- Días ISO (1 = lunes … 7 = domingo).
    trasteo_dias                smallint[] NOT NULL DEFAULT '{}'
                                CHECK (trasteo_dias <@ ARRAY[1, 2, 3, 4, 5, 6, 7]::smallint[]),
    trasteo_hora_inicio         time,
    trasteo_hora_fin            time,
    CHECK ((trasteo_hora_inicio IS NULL) = (trasteo_hora_fin IS NULL)),
    CHECK (trasteo_hora_inicio IS NULL OR trasteo_hora_fin > trasteo_hora_inicio)
);
INSERT INTO configuracion_porteria (conjunto_id) SELECT id FROM conjuntos;

-- Todo conjunto nuevo nace con su fila de configuración de portería.
CREATE FUNCTION crear_configuracion_porteria() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_porteria (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_porteria
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_porteria();

-- Autorizaciones de visita. El QR solo lleva un código aleatorio, nunca datos personales.
-- Los datos del visitante quedan en NULL al anonimizarse (Ley 1581).
CREATE TABLE autorizaciones_visita (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id           uuid NOT NULL,
    creado_por_id       uuid NOT NULL REFERENCES usuarios (id),
    nombre_visitante    text,
    documento_visitante text,
    telefono_visitante  text,
    placa_vehiculo      text CHECK (placa_vehiculo ~ '^[A-Z0-9]{3,8}$'),
    codigo_qr           uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    codigo_corto        text NOT NULL CHECK (codigo_corto ~ '^[2-9A-HJ-NP-Z]{6}$'),
    fecha_inicio        timestamptz NOT NULL,
    fecha_fin           timestamptz NOT NULL,
    origen              text NOT NULL CHECK (origen IN ('PREVIA', 'EN_PORTERIA')),
    estado              text NOT NULL CHECK (estado IN (
                            'ESPERANDO_RESIDENTE', 'PENDIENTE', 'USADO', 'RECHAZADO',
                            'EXPIRADO', 'CANCELADO')),
    respondida_por_id   uuid REFERENCES usuarios (id),
    respondida_en       timestamptz,
    creada_en           timestamptz NOT NULL DEFAULT now(),
    anonimizado_en      timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK (fecha_fin > fecha_inicio),
    CHECK (anonimizado_en IS NOT NULL
           OR (nombre_visitante IS NOT NULL AND documento_visitante IS NOT NULL))
);
-- El código corto es único entre las autorizaciones vigentes del conjunto.
CREATE UNIQUE INDEX autorizaciones_codigo_corto_idx ON autorizaciones_visita (conjunto_id, codigo_corto)
    WHERE estado IN ('ESPERANDO_RESIDENTE', 'PENDIENTE');
CREATE INDEX autorizaciones_unidad_idx ON autorizaciones_visita (unidad_id, fecha_inicio DESC);
CREATE INDEX autorizaciones_documento_idx ON autorizaciones_visita (conjunto_id, documento_visitante)
    WHERE estado IN ('ESPERANDO_RESIDENTE', 'PENDIENTE');
CREATE INDEX autorizaciones_vigentes_idx ON autorizaciones_visita (fecha_fin)
    WHERE estado IN ('ESPERANDO_RESIDENTE', 'PENDIENTE');
CREATE INDEX autorizaciones_retencion_idx ON autorizaciones_visita (creada_en)
    WHERE anonimizado_en IS NULL;

CREATE TABLE registros_acceso (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id          uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id            uuid NOT NULL,
    guarda_id            uuid NOT NULL REFERENCES usuarios (id),
    autorizacion_id      uuid UNIQUE,
    tipo                 text NOT NULL CHECK (tipo IN ('VISITANTE', 'DOMICILIO', 'PROVEEDOR')),
    nombre_persona       text,
    documento            text,
    placa                text CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    metodo_validacion    text NOT NULL CHECK (metodo_validacion IN (
                             'QR', 'CODIGO_CORTO', 'DOCUMENTO', 'BUSQUEDA_UNIDAD',
                             'APROBACION_RESIDENTE', 'PROTOCOLO_CONJUNTO')),
    documento_verificado boolean NOT NULL,
    observaciones        text,
    hora_entrada         timestamptz NOT NULL DEFAULT now(),
    hora_salida          timestamptz,
    guarda_salida_id     uuid REFERENCES usuarios (id),
    anonimizado_en       timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (autorizacion_id, conjunto_id) REFERENCES autorizaciones_visita (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK (hora_salida IS NULL OR hora_salida >= hora_entrada),
    CHECK (anonimizado_en IS NOT NULL OR nombre_persona IS NOT NULL),
    -- Sin autorización previa solo entran domicilios y proveedores, o visitantes por protocolo.
    CHECK (autorizacion_id IS NOT NULL OR metodo_validacion = 'PROTOCOLO_CONJUNTO')
);
CREATE INDEX registros_acceso_conjunto_idx ON registros_acceso (conjunto_id, hora_entrada DESC);
CREATE INDEX registros_acceso_abiertos_idx ON registros_acceso (conjunto_id) WHERE hora_salida IS NULL;
CREATE INDEX registros_acceso_retencion_idx ON registros_acceso (hora_entrada)
    WHERE anonimizado_en IS NULL;

-- Intentos fallidos de búsqueda por código (QR o código corto) por guarda, para limitar
-- que se adivinen códigos.
CREATE TABLE intentos_codigo (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    guarda_id   uuid NOT NULL REFERENCES usuarios (id),
    creado_en   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX intentos_codigo_guarda_idx ON intentos_codigo (guarda_id, creado_en DESC);

CREATE TABLE correspondencia (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id           uuid NOT NULL,
    guarda_id           uuid NOT NULL REFERENCES usuarios (id),
    tipo                text NOT NULL CHECK (tipo IN ('PAQUETE', 'SOBRE', 'DOMICILIO', 'RECIBO_PUBLICO')),
    remitente           text,
    foto_archivo_id     uuid,
    estado              text NOT NULL DEFAULT 'EN_PORTERIA' CHECK (estado IN ('EN_PORTERIA', 'ENTREGADO')),
    fecha_recepcion     timestamptz NOT NULL DEFAULT now(),
    fecha_entrega       timestamptz,
    entregado_por_id    uuid REFERENCES usuarios (id),
    recibido_por_nombre text,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (foto_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK ((estado = 'ENTREGADO') = (fecha_entrega IS NOT NULL)),
    CHECK (estado <> 'ENTREGADO' OR length(btrim(recibido_por_nombre)) > 0)
);
CREATE INDEX correspondencia_pendiente_idx ON correspondencia (conjunto_id, fecha_recepcion)
    WHERE estado = 'EN_PORTERIA';
CREATE INDEX correspondencia_unidad_idx ON correspondencia (unidad_id, fecha_recepcion DESC);

-- Minuta digital de portería: solo inserciones.
CREATE TABLE minuta (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    guarda_id       uuid NOT NULL REFERENCES usuarios (id),
    categoria       text NOT NULL CHECK (categoria IN ('NOVEDAD', 'RONDA', 'INCIDENTE', 'ENTREGA_TURNO')),
    descripcion     text NOT NULL CHECK (length(btrim(descripcion)) > 0),
    foto_archivo_id uuid,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (foto_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX minuta_conjunto_idx ON minuta (conjunto_id, creado_en DESC);

CREATE FUNCTION minuta_solo_insercion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'la minuta es de solo inserción';
END;
$$;
CREATE TRIGGER minuta_inmutable
    BEFORE UPDATE OR DELETE ON minuta
    FOR EACH ROW EXECUTE FUNCTION minuta_solo_insercion();

CREATE TABLE trasteos (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id             uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id               uuid NOT NULL,
    solicitado_por_id       uuid NOT NULL REFERENCES usuarios (id),
    tipo                    text NOT NULL CHECK (tipo IN ('ENTRADA', 'SALIDA')),
    fecha                   date NOT NULL,
    hora_inicio             time NOT NULL,
    hora_fin                time NOT NULL,
    placa_vehiculo          text NOT NULL CHECK (placa_vehiculo ~ '^[A-Z0-9]{3,8}$'),
    empresa                 text,
    -- [{"nombre": …, "documento": …}]; se vacía al anonimizar.
    personal                jsonb NOT NULL,
    estado                  text NOT NULL CHECK (estado IN (
                                'SOLICITADO', 'APROBADO', 'RECHAZADO', 'EN_CURSO', 'TERMINADO',
                                'CANCELADO')),
    aprobado_por_id         uuid REFERENCES usuarios (id),
    motivo_rechazo          text,
    iniciado_en             timestamptz,
    terminado_en            timestamptz,
    guarda_id               uuid REFERENCES usuarios (id),
    observaciones_porteria  text,
    novedades_danos         text,
    foto_novedad_archivo_id uuid,
    creado_en               timestamptz NOT NULL DEFAULT now(),
    anonimizado_en          timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (foto_novedad_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK (hora_fin > hora_inicio),
    CHECK (estado <> 'RECHAZADO' OR length(btrim(motivo_rechazo)) > 0)
);
CREATE INDEX trasteos_conjunto_fecha_idx ON trasteos (conjunto_id, fecha);
CREATE INDEX trasteos_unidad_idx ON trasteos (unidad_id, fecha DESC);

-- Llamadas de audio de la portería a la unidad. No se graba el audio.
CREATE TABLE llamadas_porteria (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id          uuid NOT NULL,
    guarda_id          uuid NOT NULL REFERENCES usuarios (id),
    autorizacion_id    uuid,
    sala_id            text NOT NULL,
    -- Datos públicos de la sala (no incluye credenciales de los participantes).
    sala_datos         jsonb NOT NULL,
    contestada_por_id  uuid REFERENCES usuarios (id),
    inicio             timestamptz NOT NULL DEFAULT now(),
    contestada_en      timestamptz,
    fin                timestamptz,
    estado             text NOT NULL DEFAULT 'TIMBRANDO' CHECK (estado IN (
                           'TIMBRANDO', 'CONTESTADA', 'NO_CONTESTADA', 'RECHAZADA', 'TERMINADA')),
    registro_acceso_id uuid,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (autorizacion_id, conjunto_id) REFERENCES autorizaciones_visita (id, conjunto_id),
    FOREIGN KEY (registro_acceso_id, conjunto_id) REFERENCES registros_acceso (id, conjunto_id),
    CHECK (estado <> 'CONTESTADA' OR contestada_en IS NOT NULL)
);
CREATE INDEX llamadas_unidad_idx ON llamadas_porteria (unidad_id, inicio DESC);
CREATE INDEX llamadas_activas_idx ON llamadas_porteria (unidad_id) WHERE estado = 'TIMBRANDO';

-- Suscripciones Web Push de cada dispositivo.
CREATE TABLE suscripciones_push (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid NOT NULL REFERENCES usuarios (id),
    endpoint    text NOT NULL UNIQUE CHECK (endpoint ~ '^https://'),
    p256dh      text NOT NULL,
    auth        text NOT NULL,
    user_agent  text,
    creada_en   timestamptz NOT NULL DEFAULT now(),
    usada_en    timestamptz
);
CREATE INDEX suscripciones_push_usuario_idx ON suscripciones_push (usuario_id);

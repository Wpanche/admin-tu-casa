-- Fase 18: integración abierta de domicilios (README, 6.27). tuCasa no recibe pedidos ni pagos:
-- aporta la entrada del domiciliario por portería. Cualquier app de domicilios implementa el
-- contrato estándar (eventos firmados con HMAC-SHA256); el secreto de firma vive en Secrets
-- Manager y aquí solo queda su referencia. La app nunca recibe datos de la unidad ni del
-- residente: solo un identificador de entrega opaco.

-- -- Apps de domicilios (las registra el SUPER_ADMIN) ---------------------------------------

CREATE TABLE proveedores_domicilios (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre         text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 2 AND 80),
    url_eventos    text NOT NULL CHECK (url_eventos ~ '^https://\S{4,}$' AND length(url_eventos) <= 308),
    -- Referencia del secreto en Secrets Manager; el valor nunca va en la base.
    secreto_ref    text NOT NULL,
    -- Últimos caracteres del secreto, para que el SUPER_ADMIN reconozca cuál está vigente.
    secreto_pista  text NOT NULL,
    estado         text NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'SUSPENDIDO')),
    creado_por_id  uuid NOT NULL REFERENCES usuarios (id),
    creado_en      timestamptz NOT NULL
);
CREATE UNIQUE INDEX proveedores_domicilios_nombre_idx ON proveedores_domicilios (lower(nombre));

-- -- Sección DOMICILIOS de la configuración del conjunto -----------------------------------

CREATE TABLE configuracion_domicilios (
    conjunto_id     uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Minutos que el domicilio sigue vigente después de la hora estimada de llegada.
    margen_minutos  integer NOT NULL DEFAULT 30 CHECK (margen_minutos BETWEEN 0 AND 240)
);
INSERT INTO configuracion_domicilios (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_domicilios() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_domicilios (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_domicilios
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_domicilios();

-- Apps que el conjunto acepta (lo aprueba el consejo en la ventana de configuración).
CREATE TABLE proveedores_domicilios_conjunto (
    conjunto_id   uuid NOT NULL REFERENCES conjuntos (id),
    proveedor_id  uuid NOT NULL REFERENCES proveedores_domicilios (id),
    aceptado_en   timestamptz NOT NULL,
    PRIMARY KEY (conjunto_id, proveedor_id)
);

-- -- Vinculación del residente con una app -------------------------------------------------

CREATE TABLE vinculaciones_domicilios (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id             uuid NOT NULL REFERENCES usuarios (id),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id              uuid NOT NULL,
    proveedor_id           uuid NOT NULL REFERENCES proveedores_domicilios (id),
    -- Opaco, generado por tuCasa al canjear el código. Es lo único que conoce la app.
    identificador_entrega  text UNIQUE,
    -- Código de un solo uso (solo su hash) y su vencimiento; se borran al canjearlo.
    codigo_hash            text,
    codigo_vence_en        timestamptz,
    consentimiento_en      timestamptz NOT NULL,
    vinculada_en           timestamptz,
    revocada_en            timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK ((codigo_hash IS NULL) = (codigo_vence_en IS NULL)),
    CHECK (vinculada_en IS NULL OR identificador_entrega IS NOT NULL)
);
CREATE UNIQUE INDEX vinculaciones_domicilios_codigo_idx
    ON vinculaciones_domicilios (proveedor_id, codigo_hash) WHERE codigo_hash IS NOT NULL;
CREATE INDEX vinculaciones_domicilios_usuario_idx
    ON vinculaciones_domicilios (usuario_id, conjunto_id) WHERE revocada_en IS NULL;
-- Una vinculación vigente por residente, unidad y app.
CREATE UNIQUE INDEX vinculaciones_domicilios_vigente_idx
    ON vinculaciones_domicilios (usuario_id, unidad_id, proveedor_id)
    WHERE revocada_en IS NULL AND vinculada_en IS NOT NULL;

-- -- Domicilios esperados en portería ------------------------------------------------------

CREATE TABLE domicilios_esperados (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id             uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id               uuid NOT NULL,
    origen                  text NOT NULL CHECK (origen IN ('INTEGRACION', 'MANUAL')),
    proveedor_id            uuid REFERENCES proveedores_domicilios (id),
    vinculacion_id          uuid REFERENCES vinculaciones_domicilios (id),
    referencia_pedido       text,
    -- App que escribió el residente en un domicilio manual (opcional).
    aplicacion              text,
    comercio                text,
    domiciliario_nombre     text,
    domiciliario_documento  text,
    placa                   text CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    llegada_estimada        timestamptz,
    desde                   timestamptz NOT NULL,
    vence_en                timestamptz NOT NULL,
    estado                  text NOT NULL DEFAULT 'ESPERADO' CHECK (estado IN (
                                'ESPERADO', 'INGRESO', 'SALIDA', 'CANCELADO', 'VENCIDO')),
    registro_acceso_id      uuid,
    creado_por_id           uuid REFERENCES usuarios (id),
    creado_en               timestamptz NOT NULL,
    anonimizado_en          timestamptz,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (registro_acceso_id, conjunto_id) REFERENCES registros_acceso (id, conjunto_id),
    CHECK (vence_en > desde),
    CHECK (origen = 'MANUAL' OR (proveedor_id IS NOT NULL AND vinculacion_id IS NOT NULL
                                 AND referencia_pedido IS NOT NULL)),
    CHECK (origen = 'INTEGRACION' OR creado_por_id IS NOT NULL),
    CHECK ((estado IN ('INGRESO', 'SALIDA')) = (registro_acceso_id IS NOT NULL))
);
CREATE UNIQUE INDEX domicilios_esperados_pedido_idx
    ON domicilios_esperados (proveedor_id, referencia_pedido) WHERE origen = 'INTEGRACION';
CREATE UNIQUE INDEX domicilios_esperados_acceso_idx
    ON domicilios_esperados (registro_acceso_id) WHERE registro_acceso_id IS NOT NULL;
CREATE INDEX domicilios_esperados_vigentes_idx
    ON domicilios_esperados (conjunto_id, vence_en) WHERE estado IN ('ESPERADO', 'INGRESO');
CREATE INDEX domicilios_esperados_retencion_idx
    ON domicilios_esperados (creado_en) WHERE anonimizado_en IS NULL;

-- -- Eventos con las apps: registro de los entrantes y cola de los salientes ---------------

CREATE TABLE eventos_domicilios (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proveedor_id     uuid NOT NULL REFERENCES proveedores_domicilios (id),
    direccion        text NOT NULL CHECK (direccion IN ('ENTRANTE', 'SALIENTE')),
    evento_id        text NOT NULL CHECK (length(evento_id) BETWEEN 1 AND 100),
    tipo             text NOT NULL,
    -- Sin datos personales del residente ni del domiciliario.
    cuerpo           jsonb NOT NULL,
    estado           text NOT NULL CHECK (estado IN (
                         'RECIBIDO', 'PROCESADO', 'RECHAZADO',
                         'PENDIENTE_ENVIO', 'ENVIADO', 'FALLIDO')),
    intentos         integer NOT NULL DEFAULT 0,
    error            text,
    proximo_intento  timestamptz,
    tomado_en        timestamptz,
    creado_en        timestamptz NOT NULL,
    actualizado_en   timestamptz NOT NULL,
    UNIQUE (proveedor_id, direccion, evento_id),
    CHECK ((direccion = 'ENTRANTE') = (estado IN ('RECIBIDO', 'PROCESADO', 'RECHAZADO')))
);
CREATE INDEX eventos_domicilios_cola_idx
    ON eventos_domicilios (proximo_intento) WHERE estado = 'PENDIENTE_ENVIO';
CREATE INDEX eventos_domicilios_recientes_idx ON eventos_domicilios (creado_en DESC);

-- -- Portería: la entrada de un domicilio esperado no necesita autorización de visita -------

ALTER TABLE registros_acceso DROP CONSTRAINT registros_acceso_metodo_validacion_check;
ALTER TABLE registros_acceso ADD CONSTRAINT registros_acceso_metodo_validacion_check
    CHECK (metodo_validacion IN (
        'QR', 'CODIGO_CORTO', 'DOCUMENTO', 'BUSQUEDA_UNIDAD',
        'APROBACION_RESIDENTE', 'PROTOCOLO_CONJUNTO', 'DOMICILIO_ESPERADO'));
ALTER TABLE registros_acceso DROP CONSTRAINT registros_acceso_check2;
ALTER TABLE registros_acceso ADD CONSTRAINT registros_acceso_sin_autorizacion_check
    CHECK (autorizacion_id IS NOT NULL
           OR metodo_validacion IN ('PROTOCOLO_CONJUNTO', 'DOMICILIO_ESPERADO'));

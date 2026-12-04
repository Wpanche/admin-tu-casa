-- Fase 17: comercio vecinal (README, 6.26). Emprendimientos del conjunto y del vecindario sin
-- costo, y tiendas cercanas que pagan una pauta a la plataforma para aparecer, filtradas por
-- cercanía y pago. El dinero de las pautas es de tuCasa: ninguna tabla de pautas se liga a la
-- cartera de un conjunto.

-- -- Ubicación del conjunto (la registra el SUPER_ADMIN; sin ella no hay tiendas cercanas) --

CREATE TABLE ubicaciones_conjunto (
    conjunto_id        uuid PRIMARY KEY REFERENCES conjuntos (id),
    latitud            numeric(9, 6) NOT NULL CHECK (latitud BETWEEN -90 AND 90),
    longitud           numeric(9, 6) NOT NULL CHECK (longitud BETWEEN -180 AND 180),
    actualizada_por_id uuid NOT NULL REFERENCES usuarios (id),
    actualizada_en     timestamptz NOT NULL
);

-- -- Sección COMERCIO de la configuración del conjunto -------------------------------------

CREATE TABLE configuracion_comercio (
    conjunto_id                uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Apagada por defecto: el reglamento puede limitar el comercio en las viviendas.
    emprendimientos_habilitados boolean NOT NULL DEFAULT false,
    -- Reportes abiertos de usuarios distintos que pausan una publicación en el conjunto.
    reportes_para_pausar       integer NOT NULL DEFAULT 3 CHECK (reportes_para_pausar BETWEEN 1 AND 20)
);
INSERT INTO configuracion_comercio (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_comercio() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_comercio (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_comercio
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_comercio();

-- -- Categorías (las administra el SUPER_ADMIN) ---------------------------------------------

CREATE TABLE categorias_comercio (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre    text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 2 AND 60),
    activa    boolean NOT NULL DEFAULT true,
    creada_en timestamptz NOT NULL
);
CREATE UNIQUE INDEX categorias_comercio_nombre_idx ON categorias_comercio (lower(nombre));

-- -- Tiendas cercanas (nivel de plataforma) ------------------------------------------------

CREATE TABLE tiendas (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    razon_social     text NOT NULL CHECK (length(btrim(razon_social)) BETWEEN 2 AND 150),
    nombre_comercial text NOT NULL CHECK (length(btrim(nombre_comercial)) BETWEEN 2 AND 100),
    tipo_documento   text NOT NULL CHECK (tipo_documento IN ('NIT', 'CEDULA')),
    documento        text NOT NULL CHECK (documento ~ '^[0-9]{5,15}(-[0-9])?$'),
    direccion        text NOT NULL CHECK (length(btrim(direccion)) BETWEEN 5 AND 200),
    latitud          numeric(9, 6) NOT NULL CHECK (latitud BETWEEN -90 AND 90),
    longitud         numeric(9, 6) NOT NULL CHECK (longitud BETWEEN -180 AND 180),
    categoria_id     uuid NOT NULL REFERENCES categorias_comercio (id),
    descripcion      text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 10 AND 1000),
    horario          text CHECK (horario IS NULL OR length(btrim(horario)) BETWEEN 3 AND 200),
    whatsapp         text CHECK (whatsapp ~ '^\+?[0-9]{7,15}$'),
    telefono         text CHECK (telefono ~ '^\+?[0-9]{7,15}$'),
    sitio_web        text CHECK (sitio_web ~ '^https://[^\s]{4,300}$'),
    estado           text NOT NULL DEFAULT 'BORRADOR'
                         CHECK (estado IN ('BORRADOR', 'VERIFICADA', 'SUSPENDIDA')),
    verificada_por_id uuid REFERENCES usuarios (id),
    verificada_en    timestamptz,
    motivo_suspension text CHECK (motivo_suspension IS NULL
                                  OR length(btrim(motivo_suspension)) BETWEEN 3 AND 500),
    creada_por_id    uuid NOT NULL REFERENCES usuarios (id),
    creada_en        timestamptz NOT NULL,
    actualizada_en   timestamptz NOT NULL,
    -- Al menos un canal de contacto (art. 53 de la Ley 1480).
    CHECK (whatsapp IS NOT NULL OR telefono IS NOT NULL OR sitio_web IS NOT NULL),
    CHECK ((estado = 'BORRADOR') = (verificada_en IS NULL)),
    CHECK ((verificada_en IS NULL) = (verificada_por_id IS NULL)),
    CHECK ((estado = 'SUSPENDIDA') = (motivo_suspension IS NOT NULL)),
    UNIQUE (tipo_documento, documento)
);

-- -- Planes de publicidad (versionados: una versión nueva es una fila nueva) ----------------

CREATE TABLE planes_publicidad (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre              text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 2 AND 80),
    radio_km            numeric(5, 2) NOT NULL CHECK (radio_km BETWEEN 0.5 AND 50),
    valor_mensual       bigint NOT NULL CHECK (valor_mensual BETWEEN 1 AND 1000000000),
    descuento_anual_pct numeric(5, 2) NOT NULL DEFAULT 0 CHECK (descuento_anual_pct BETWEEN 0 AND 90),
    vigente_desde       date NOT NULL,
    vigente_hasta       date CHECK (vigente_hasta IS NULL OR vigente_hasta >= vigente_desde),
    creado_por_id       uuid NOT NULL REFERENCES usuarios (id),
    creado_en           timestamptz NOT NULL
);

-- Un plan no cambia sus condiciones: para cambiarlas se crea otro y se retira el anterior.
CREATE FUNCTION planes_publicidad_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Un plan de publicidad no se borra';
    END IF;
    IF (NEW.nombre, NEW.radio_km, NEW.valor_mensual, NEW.descuento_anual_pct, NEW.vigente_desde)
       IS DISTINCT FROM
       (OLD.nombre, OLD.radio_km, OLD.valor_mensual, OLD.descuento_anual_pct, OLD.vigente_desde)
    THEN
        RAISE EXCEPTION 'Las condiciones de un plan de publicidad no cambian';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER planes_publicidad_sin_cambios
    BEFORE UPDATE OR DELETE ON planes_publicidad
    FOR EACH ROW EXECUTE FUNCTION planes_publicidad_inmutables();

-- -- Pautas: lo que la tienda paga a la plataforma por aparecer -----------------------------

CREATE TABLE pautas_tienda (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tienda_id              uuid NOT NULL REFERENCES tiendas (id),
    plan_id                uuid NOT NULL REFERENCES planes_publicidad (id),
    periodicidad           text NOT NULL CHECK (periodicidad IN ('MENSUAL', 'ANUAL')),
    desde                  date NOT NULL,
    hasta                  date NOT NULL CHECK (hasta > desde),
    -- Copias del plan al crear la pauta: cambiar o retirar el plan no las altera.
    radio_km               numeric(5, 2) NOT NULL CHECK (radio_km BETWEEN 0.5 AND 50),
    valor                  bigint NOT NULL CHECK (valor > 0),
    estado                 text NOT NULL DEFAULT 'PENDIENTE_PAGO'
                               CHECK (estado IN ('PENDIENTE_PAGO', 'PAGADA', 'ANULADA')),
    referencia_pago        text CHECK (referencia_pago IS NULL
                                       OR length(btrim(referencia_pago)) BETWEEN 3 AND 100),
    pagada_en              timestamptz,
    pago_registrado_por_id uuid REFERENCES usuarios (id),
    motivo_anulacion       text CHECK (motivo_anulacion IS NULL
                                       OR length(btrim(motivo_anulacion)) BETWEEN 3 AND 500),
    anulada_en             timestamptz,
    creada_por_id          uuid NOT NULL REFERENCES usuarios (id),
    creada_en              timestamptz NOT NULL,
    CHECK ((estado = 'PAGADA') = (pagada_en IS NOT NULL) OR estado = 'ANULADA'),
    CHECK ((pagada_en IS NULL) = (pago_registrado_por_id IS NULL)),
    CHECK ((pagada_en IS NULL) = (referencia_pago IS NULL)),
    CHECK ((estado = 'ANULADA') = (anulada_en IS NOT NULL)),
    CHECK ((anulada_en IS NULL) = (motivo_anulacion IS NULL))
);
CREATE INDEX pautas_tienda_tienda_idx ON pautas_tienda (tienda_id, hasta DESC);
-- Dos pautas vigentes de la misma tienda no se cruzan.
ALTER TABLE pautas_tienda ADD CONSTRAINT pautas_tienda_sin_cruce
    EXCLUDE USING gist (tienda_id WITH =, daterange(desde, hasta) WITH &&)
    WHERE (estado <> 'ANULADA');

-- -- Bloqueos por conjunto (los aprueba el consejo por la ventana de configuración) ---------

CREATE TABLE tiendas_bloqueadas (
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    tienda_id    uuid NOT NULL REFERENCES tiendas (id),
    bloqueada_en timestamptz NOT NULL,
    PRIMARY KEY (conjunto_id, tienda_id)
);

-- -- Conteos agregados por día: nunca quién vio o tocó ---------------------------------------

CREATE TABLE estadisticas_pauta (
    pauta_id       uuid NOT NULL REFERENCES pautas_tienda (id),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    fecha          date NOT NULL,
    impresiones    integer NOT NULL DEFAULT 0 CHECK (impresiones >= 0),
    clics_contacto integer NOT NULL DEFAULT 0 CHECK (clics_contacto >= 0),
    PRIMARY KEY (pauta_id, conjunto_id, fecha)
);

CREATE TABLE preferencias_publicidad (
    usuario_id            uuid PRIMARY KEY REFERENCES usuarios (id),
    oculta_tarjeta_inicio boolean NOT NULL,
    actualizada_en        timestamptz NOT NULL
);

-- -- Emprendimientos (sin costo) ------------------------------------------------------------

CREATE TABLE emprendimientos (
    id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id                 uuid NOT NULL REFERENCES conjuntos (id),
    -- CONJUNTO: lo publica un residente. VECINDARIO: un residente postula a alguien de fuera.
    origen                      text NOT NULL CHECK (origen IN ('CONJUNTO', 'VECINDARIO')),
    unidad_id                   uuid,
    usuario_id                  uuid NOT NULL REFERENCES usuarios (id),
    nombre                      text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 2 AND 100),
    responsable_nombre          text NOT NULL
                                    CHECK (length(btrim(responsable_nombre)) BETWEEN 2 AND 100),
    categoria_id                uuid NOT NULL REFERENCES categorias_comercio (id),
    descripcion                 text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 10 AND 1000),
    horario                     text CHECK (horario IS NULL OR length(btrim(horario)) BETWEEN 3 AND 200),
    whatsapp                    text CHECK (whatsapp ~ '^\+?[0-9]{7,15}$'),
    telefono                    text CHECK (telefono ~ '^\+?[0-9]{7,15}$'),
    sitio_web                   text CHECK (sitio_web ~ '^https://[^\s]{4,300}$'),
    mostrar_unidad              boolean NOT NULL DEFAULT false,
    foto_ids                    uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(foto_ids) <= 5),
    consentimiento_datos_en     timestamptz NOT NULL,
    declaracion_cumplimiento_en timestamptz NOT NULL,
    estado                      text NOT NULL DEFAULT 'PENDIENTE' CHECK (estado IN (
                                    'PENDIENTE', 'PUBLICADO', 'RECHAZADO', 'PAUSADO', 'RETIRADO')),
    revisado_por_id             uuid REFERENCES usuarios (id),
    revisado_en                 timestamptz,
    motivo                      text CHECK (motivo IS NULL OR length(btrim(motivo)) BETWEEN 3 AND 500),
    creado_en                   timestamptz NOT NULL,
    actualizado_en              timestamptz NOT NULL,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (whatsapp IS NOT NULL OR telefono IS NOT NULL OR sitio_web IS NOT NULL),
    CHECK ((origen = 'CONJUNTO') = (unidad_id IS NOT NULL)),
    CHECK (origen = 'CONJUNTO' OR NOT mostrar_unidad),
    CHECK (estado NOT IN ('RECHAZADO', 'PAUSADO') OR motivo IS NOT NULL)
);
CREATE INDEX emprendimientos_conjunto_idx ON emprendimientos (conjunto_id, estado);

-- -- Reportes de publicaciones (canal de quejas) --------------------------------------------

CREATE TABLE reportes_publicacion (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    tipo_publicacion text NOT NULL CHECK (tipo_publicacion IN ('TIENDA', 'EMPRENDIMIENTO')),
    publicacion_id   uuid NOT NULL,
    usuario_id       uuid NOT NULL REFERENCES usuarios (id),
    motivo           text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 3 AND 500),
    estado           text NOT NULL DEFAULT 'ABIERTO'
                         CHECK (estado IN ('ABIERTO', 'ATENDIDO', 'DESCARTADO')),
    atendido_por_id  uuid REFERENCES usuarios (id),
    atendido_en      timestamptz,
    respuesta        text CHECK (respuesta IS NULL OR length(btrim(respuesta)) BETWEEN 3 AND 500),
    creado_en        timestamptz NOT NULL,
    CHECK ((estado = 'ABIERTO') = (atendido_en IS NULL)),
    CHECK ((atendido_en IS NULL) = (atendido_por_id IS NULL)),
    CHECK ((atendido_en IS NULL) = (respuesta IS NULL))
);
-- Un reporte abierto por usuario, conjunto y publicación.
CREATE UNIQUE INDEX reportes_publicacion_abierto_idx
    ON reportes_publicacion (conjunto_id, tipo_publicacion, publicacion_id, usuario_id)
    WHERE estado = 'ABIERTO';
CREATE INDEX reportes_publicacion_estado_idx
    ON reportes_publicacion (tipo_publicacion, estado, creado_en);

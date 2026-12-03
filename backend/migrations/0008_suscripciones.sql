-- Fase 8: plataforma SaaS. Tarifa base general (con versiones), suscripción de cada
-- conjunto, condiciones negociadas, facturas de suscripción y sus pagos (README, 5.8 y 6.9).
-- Nada de esto trae valores iniciales: el SUPER_ADMIN define la tarifa y los datos del emisor.

-- Versiones de la tarifa base general. Una versión no se modifica: un cambio es una versión
-- nueva con su fecha de vigencia, y las facturas ya emitidas no cambian.
CREATE TABLE planes_tarifarios (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre                   text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 100),
    vigente_desde            date NOT NULL UNIQUE,
    valor_minimo_mensual     bigint NOT NULL CHECK (valor_minimo_mensual >= 0),
    descuento_pago_anual_pct numeric(5, 2) NOT NULL
                             CHECK (descuento_pago_anual_pct >= 0 AND descuento_pago_anual_pct < 100),
    dias_prueba              integer NOT NULL CHECK (dias_prueba BETWEEN 0 AND 365),
    dias_gracia              integer NOT NULL CHECK (dias_gracia BETWEEN 0 AND 365),
    -- Días entre la emisión de la factura y su vencimiento.
    dias_pago                integer NOT NULL CHECK (dias_pago BETWEEN 1 AND 90),
    creado_por_id            uuid NOT NULL REFERENCES usuarios (id),
    creado_en                timestamptz NOT NULL DEFAULT now()
);

-- Tramos de viviendas de cada versión: todas las viviendas se cobran al valor del tramo en
-- el que cae el total del conjunto. Los tramos empiezan en 1, son contiguos y el último es
-- abierto (lo valida la aplicación al crear la versión).
CREATE TABLE tramos_tarifa (
    plan_tarifario_id  uuid NOT NULL REFERENCES planes_tarifarios (id),
    viviendas_desde    integer NOT NULL CHECK (viviendas_desde >= 1),
    viviendas_hasta    integer CHECK (viviendas_hasta >= viviendas_desde),
    valor_por_vivienda bigint NOT NULL CHECK (valor_por_vivienda > 0),
    PRIMARY KEY (plan_tarifario_id, viviendas_desde)
);

CREATE FUNCTION tarifas_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'una versión de la tarifa base no se modifica: crea una versión nueva';
END;
$$;
CREATE TRIGGER planes_tarifarios_inmutables
    BEFORE UPDATE OR DELETE ON planes_tarifarios
    FOR EACH ROW EXECUTE FUNCTION tarifas_inmutables();
CREATE TRIGGER tramos_tarifa_inmutables
    BEFORE UPDATE OR DELETE ON tramos_tarifa
    FOR EACH ROW EXECUTE FUNCTION tarifas_inmutables();

-- Datos de tuCasa que aparecen en la factura de suscripción (una sola fila).
CREATE TABLE datos_facturacion_plataforma (
    unica              boolean PRIMARY KEY DEFAULT true CHECK (unica),
    razon_social       text NOT NULL CHECK (length(btrim(razon_social)) BETWEEN 1 AND 200),
    nit                text NOT NULL CHECK (nit ~ '^[0-9]{6,12}(-[0-9])?$'),
    direccion          text NOT NULL CHECK (length(btrim(direccion)) BETWEEN 1 AND 200),
    ciudad             text NOT NULL CHECK (length(btrim(ciudad)) BETWEEN 1 AND 100),
    telefono           text CHECK (length(telefono) <= 30),
    email              citext NOT NULL,
    -- Cuenta y forma de pago que la factura indica al conjunto.
    instrucciones_pago text NOT NULL CHECK (length(btrim(instrucciones_pago)) BETWEEN 1 AND 1000),
    actualizado_por_id uuid NOT NULL REFERENCES usuarios (id),
    actualizado_en     timestamptz NOT NULL
);

CREATE TABLE suscripciones (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL UNIQUE REFERENCES conjuntos (id),
    estado             text NOT NULL
                       CHECK (estado IN ('PRUEBA', 'ACTIVA', 'EN_MORA', 'SUSPENDIDA', 'CANCELADA')),
    periodicidad       text NOT NULL CHECK (periodicidad IN ('MENSUAL', 'ANUAL')),
    fecha_inicio       date NOT NULL,
    -- Último día de la prueba; el cobro empieza al día siguiente.
    fin_prueba         date CHECK (fin_prueba >= fecha_inicio),
    creada_por_id      uuid NOT NULL REFERENCES usuarios (id),
    creada_en          timestamptz NOT NULL,
    cancelada_en       timestamptz,
    motivo_cancelacion text CHECK (length(motivo_cancelacion) <= 500),
    UNIQUE (id, conjunto_id),
    CHECK ((estado = 'CANCELADA') = (cancelada_en IS NOT NULL)),
    CHECK ((cancelada_en IS NULL) = (motivo_cancelacion IS NULL))
);

-- Condiciones negociadas con un conjunto: reemplazan el valor de la tarifa base mientras
-- estén vigentes. Dos condiciones del mismo tipo no se cruzan en el tiempo.
CREATE TABLE condiciones_negociadas (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    suscripcion_id  uuid NOT NULL REFERENCES suscripciones (id),
    tipo            text NOT NULL CHECK (tipo IN (
                        'PRECIO_POR_VIVIENDA', 'PRECIO_FIJO_MENSUAL', 'DESCUENTO_PCT',
                        'MINIMO_MENSUAL', 'DESCUENTO_ANUAL_PCT', 'DIAS_PRUEBA', 'DIAS_GRACIA')),
    valor           numeric(14, 2) NOT NULL CHECK (valor >= 0),
    vigente_desde   date NOT NULL,
    vigente_hasta   date CHECK (vigente_hasta >= vigente_desde),
    motivo          text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 1 AND 500),
    aprobada_por_id uuid NOT NULL REFERENCES usuarios (id),
    registrada_en   timestamptz NOT NULL,
    EXCLUDE USING gist (
        suscripcion_id WITH =, tipo WITH =, daterange(vigente_desde, vigente_hasta, '[]') WITH &&
    )
);
CREATE INDEX condiciones_negociadas_suscripcion_idx ON condiciones_negociadas (suscripcion_id);

CREATE TABLE facturas_suscripcion (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    -- Consecutivo de la plataforma (no por conjunto: el emisor es tuCasa).
    numero             integer NOT NULL UNIQUE CHECK (numero > 0),
    suscripcion_id     uuid NOT NULL,
    conjunto_id        uuid NOT NULL,
    periodo_desde      date NOT NULL,
    periodo_hasta      date NOT NULL,
    periodicidad       text NOT NULL CHECK (periodicidad IN ('MENSUAL', 'ANUAL')),
    -- Foto de las viviendas activas al facturar.
    cantidad_viviendas integer NOT NULL CHECK (cantidad_viviendas >= 0),
    valor_base         bigint NOT NULL CHECK (valor_base >= 0),
    -- Detalle de cada paso del cálculo (lo muestra el PDF).
    descuentos         jsonb NOT NULL,
    valor_total        bigint NOT NULL CHECK (valor_total >= 0),
    valor_pagado       bigint NOT NULL DEFAULT 0 CHECK (valor_pagado >= 0 AND valor_pagado <= valor_total),
    fecha_emision      date NOT NULL,
    fecha_vencimiento  date NOT NULL CHECK (fecha_vencimiento >= fecha_emision),
    estado             text NOT NULL CHECK (estado IN ('PENDIENTE', 'PAGADA', 'VENCIDA', 'ANULADA')),
    emitida_en         timestamptz NOT NULL,
    anulada_en         timestamptz,
    motivo_anulacion   text CHECK (length(motivo_anulacion) <= 500),
    FOREIGN KEY (suscripcion_id, conjunto_id) REFERENCES suscripciones (id, conjunto_id),
    CHECK (periodo_hasta >= periodo_desde),
    CHECK ((estado = 'ANULADA') = (anulada_en IS NOT NULL)),
    CHECK ((anulada_en IS NULL) = (motivo_anulacion IS NULL)),
    CHECK (estado <> 'PAGADA' OR valor_pagado = valor_total)
);
-- Un periodo tiene una sola factura vigente; anularla permite emitirla de nuevo.
CREATE UNIQUE INDEX facturas_suscripcion_periodo_idx
    ON facturas_suscripcion (suscripcion_id, periodo_desde) WHERE estado <> 'ANULADA';
CREATE INDEX facturas_suscripcion_conjunto_idx ON facturas_suscripcion (conjunto_id, periodo_desde);

-- Pagos registrados a mano por el SUPER_ADMIN (transferencia o consignación). No se editan.
CREATE TABLE pagos_suscripcion (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    factura_id        uuid NOT NULL REFERENCES facturas_suscripcion (id),
    monto             bigint NOT NULL CHECK (monto > 0),
    metodo            text NOT NULL CHECK (metodo IN ('TRANSFERENCIA', 'CONSIGNACION')),
    referencia        text NOT NULL CHECK (length(btrim(referencia)) BETWEEN 1 AND 100),
    fecha_pago        date NOT NULL,
    registrado_por_id uuid NOT NULL REFERENCES usuarios (id),
    registrado_en     timestamptz NOT NULL
);
CREATE INDEX pagos_suscripcion_factura_idx ON pagos_suscripcion (factura_id);
CREATE FUNCTION pagos_suscripcion_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'pagos_suscripcion es de solo inserción';
END;
$$;
CREATE TRIGGER pagos_suscripcion_solo_insercion
    BEFORE UPDATE OR DELETE ON pagos_suscripcion
    FOR EACH ROW EXECUTE FUNCTION pagos_suscripcion_inmutables();

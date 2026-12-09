-- Reservas de zonas comunes y de celdas de parqueadero para externos (README, 6.31): personas
-- sin cuenta en el conjunto piden desde la página pública, la administración aprueba y el
-- externo paga con Wompi o con una transferencia a la llave Bre-B del conjunto.

-- Qué se ofrece a externos y a qué precio (secciones ZONAS_COMUNES y PARQUEADEROS, con la
-- aprobación del consejo).
ALTER TABLE zonas_comunes
    ADD COLUMN externos       boolean NOT NULL DEFAULT false,
    ADD COLUMN valor_externos bigint NOT NULL DEFAULT 0 CHECK (valor_externos >= 0);

-- Solo una celda de visitantes se reserva por días a un externo.
ALTER TABLE parqueaderos
    ADD COLUMN reservable_externos boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT parqueaderos_reservable_externos_check
        CHECK (NOT reservable_externos OR categoria = 'VISITANTE');

ALTER TABLE configuracion_parqueaderos
    ADD COLUMN valor_dia_externo bigint NOT NULL DEFAULT 0 CHECK (valor_dia_externo >= 0),
    ADD COLUMN max_dias_externo  integer NOT NULL DEFAULT 3
                                 CHECK (max_dias_externo BETWEEN 1 AND 30);

-- Horas que tiene el externo para pagar una reserva aprobada (zonas y celdas).
ALTER TABLE configuracion_zonas
    ADD COLUMN horas_pago_externo integer NOT NULL DEFAULT 24
                                  CHECK (horas_pago_externo BETWEEN 1 AND 168);

CREATE TABLE reservas_externas (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    recurso            text NOT NULL CHECK (recurso IN ('ZONA', 'PARQUEADERO')),
    zona_comun_id      uuid,
    parqueadero_id     uuid,
    -- La franja: en una zona, fecha y horas locales (como las reservas de los residentes);
    -- en una celda, días completos. ``desde`` y ``hasta`` la guardan como instantes.
    fecha              date NOT NULL,
    hora_inicio        time,
    hora_fin           time,
    dias               integer CHECK (dias BETWEEN 1 AND 30),
    desde              timestamptz NOT NULL,
    hasta              timestamptz NOT NULL,
    asistentes         integer CHECK (asistentes BETWEEN 1 AND 10000),
    tipo_vehiculo      text CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    placa              text CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    -- Quién reserva. Se borra al cumplirse la retención de datos de visitantes (Ley 1581).
    nombre             text CHECK (length(btrim(nombre)) BETWEEN 3 AND 120),
    tipo_documento     text CHECK (tipo_documento IN ('CC', 'CE', 'NIT', 'PASAPORTE', 'PPT')),
    documento          text CHECK (documento ~ '^[A-Za-z0-9-]{3,20}$'),
    correo             citext CHECK (length(correo) BETWEEN 6 AND 254),
    telefono           text CHECK (length(telefono) BETWEEN 7 AND 20),
    observaciones      text CHECK (length(observaciones) <= 1000),
    valor              bigint NOT NULL CHECK (valor >= 0),
    estado             text NOT NULL CHECK (estado IN (
                           'SOLICITADA', 'APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA',
                           'RECHAZADA', 'VENCIDA', 'CANCELADA')),
    -- Enlace del externo para consultar, pagar o cancelar: solo se guarda su hash.
    token_hash         text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    pagar_antes        timestamptz,
    motivo             text CHECK (length(motivo) BETWEEN 5 AND 1000),
    resuelta_por_id    uuid REFERENCES usuarios (id),
    resuelta_en        timestamptz,
    pagada_en          timestamptz,
    cancelada_por      text CHECK (cancelada_por IN ('EXTERNO', 'ADMINISTRACION')),
    cancelada_en       timestamptz,
    acepta_reglamento  boolean NOT NULL CHECK (acepta_reglamento),
    autoriza_datos     boolean NOT NULL CHECK (autoriza_datos),
    anonimizada_en     timestamptz,
    creada_en          timestamptz NOT NULL DEFAULT now(),
    actualizada_en     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id),
    FOREIGN KEY (zona_comun_id, conjunto_id) REFERENCES zonas_comunes (id, conjunto_id),
    FOREIGN KEY (parqueadero_id, conjunto_id) REFERENCES parqueaderos (id, conjunto_id),
    CHECK (hasta > desde),
    CHECK (anonimizada_en IS NOT NULL OR (nombre IS NOT NULL AND tipo_documento IS NOT NULL
           AND documento IS NOT NULL AND correo IS NOT NULL AND telefono IS NOT NULL)),
    CHECK (anonimizada_en IS NULL OR (nombre IS NULL AND documento IS NULL AND correo IS NULL
           AND telefono IS NULL AND placa IS NULL AND observaciones IS NULL)),
    CHECK (recurso <> 'ZONA' OR (
        zona_comun_id IS NOT NULL AND parqueadero_id IS NULL AND hora_inicio IS NOT NULL
        AND hora_fin > hora_inicio AND asistentes IS NOT NULL AND dias IS NULL
        AND tipo_vehiculo IS NULL AND placa IS NULL)),
    CHECK (recurso <> 'PARQUEADERO' OR (
        parqueadero_id IS NOT NULL AND zona_comun_id IS NULL AND dias IS NOT NULL
        AND tipo_vehiculo IS NOT NULL AND (placa IS NOT NULL OR anonimizada_en IS NOT NULL)
        AND hora_inicio IS NULL AND hora_fin IS NULL AND asistentes IS NULL)),
    CHECK (estado <> 'APROBADA' OR pagar_antes IS NOT NULL),
    -- El externo puede cancelar sin explicar; la administración siempre dice por qué.
    CHECK (estado <> 'RECHAZADA' OR motivo IS NOT NULL),
    CHECK (cancelada_por IS DISTINCT FROM 'ADMINISTRACION' OR motivo IS NOT NULL),
    CHECK ((estado = 'CANCELADA') = (cancelada_por IS NOT NULL)),
    CHECK ((cancelada_por IS NULL) = (cancelada_en IS NULL)),
    CHECK (estado NOT IN ('APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA', 'RECHAZADA')
           OR resuelta_en IS NOT NULL),
    CHECK (pagada_en IS NULL OR valor > 0),
    -- Dos reservas vivas de la misma celda nunca se cruzan.
    EXCLUDE USING gist (parqueadero_id WITH =, tstzrange(desde, hasta) WITH &&)
        WHERE (recurso = 'PARQUEADERO'
               AND estado IN ('SOLICITADA', 'APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA')),
    EXCLUDE USING gist (zona_comun_id WITH =, tstzrange(desde, hasta) WITH &&)
        WHERE (recurso = 'ZONA'
               AND estado IN ('SOLICITADA', 'APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA'))
);
CREATE INDEX reservas_externas_vivas_idx ON reservas_externas (conjunto_id, estado, desde)
    WHERE estado IN ('SOLICITADA', 'APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA');
CREATE INDEX reservas_externas_correo_idx ON reservas_externas (conjunto_id, correo)
    WHERE estado IN ('SOLICITADA', 'APROBADA', 'PAGO_EN_REVISION');

-- Pagos de una reserva externa: el checkout de Wompi o la transferencia a la llave Bre-B que
-- el externo reporta y la administración verifica.
CREATE TABLE pagos_reserva_externa (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id              uuid NOT NULL REFERENCES conjuntos (id),
    reserva_id               uuid NOT NULL,
    metodo                   text NOT NULL CHECK (metodo IN ('WOMPI', 'LLAVE_BRE_B')),
    monto                    bigint NOT NULL CHECK (monto > 0),
    referencia               text NOT NULL UNIQUE CHECK (length(referencia) BETWEEN 8 AND 60),
    wompi_transaccion_id     text UNIQUE,
    wompi_modo               text CHECK (wompi_modo IN ('PRUEBAS', 'PRODUCCION')),
    referencia_transferencia text CHECK (length(btrim(referencia_transferencia)) BETWEEN 4 AND 60),
    estado                   text NOT NULL CHECK (estado IN (
                                 'PENDIENTE', 'EN_REVISION', 'APROBADO', 'RECHAZADO', 'ANULADO')),
    motivo_rechazo           text CHECK (length(motivo_rechazo) BETWEEN 5 AND 1000),
    revisado_por_id          uuid REFERENCES usuarios (id),
    creado_en                timestamptz NOT NULL DEFAULT now(),
    actualizado_en           timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (reserva_id, conjunto_id) REFERENCES reservas_externas (id, conjunto_id),
    CHECK ((metodo = 'LLAVE_BRE_B') = (referencia_transferencia IS NOT NULL)),
    CHECK (metodo = 'WOMPI' OR estado <> 'PENDIENTE'),
    CHECK (estado <> 'RECHAZADO' OR motivo_rechazo IS NOT NULL)
);
CREATE INDEX pagos_reserva_externa_reserva_idx ON pagos_reserva_externa (reserva_id);
CREATE INDEX pagos_reserva_externa_pendientes_idx ON pagos_reserva_externa (creado_en)
    WHERE estado = 'PENDIENTE';
-- Una transferencia no se reporta dos veces en el conjunto.
CREATE UNIQUE INDEX pagos_reserva_externa_llave_idx
    ON pagos_reserva_externa (conjunto_id, upper(btrim(referencia_transferencia)))
    WHERE metodo = 'LLAVE_BRE_B' AND estado <> 'RECHAZADO';

-- Factura electrónica de la reserva pagada (si el conjunto factura las zonas o el parqueadero).
ALTER TABLE facturas_electronicas DROP CONSTRAINT facturas_electronicas_origen_check;
ALTER TABLE facturas_electronicas ADD CONSTRAINT facturas_electronicas_origen_check
    CHECK (origen IN ('COBRO_PARQUEADERO', 'RESERVA_ZONA', 'RESERVA_EXTERNA',
                      'OTRO_INGRESO_GRAVADO'));

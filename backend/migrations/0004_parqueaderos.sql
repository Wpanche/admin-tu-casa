-- Fase 4: parqueaderos, cobro de parqueadero de visitantes, pagos con Wompi y llave
-- Bre-B, turnos de caja y canales de recaudo.

-- El guarda puede exonerar cobros de parqueadero solo si el conjunto lo autoriza.
ALTER TABLE configuracion_porteria
    ADD COLUMN guarda_puede_exonerar boolean NOT NULL DEFAULT false;

-- Reglas de parqueaderos y de cobro a visitantes (se cambian con el motor de
-- configuración). Los valores por defecto son los del README (secciones 5.1 y 6.10):
-- un conjunto nuevo no tiene parqueaderos ni cobra hasta que lo configure.
CREATE TABLE configuracion_parqueaderos (
    conjunto_id                    uuid PRIMARY KEY REFERENCES conjuntos (id),
    modalidad                      text NOT NULL DEFAULT 'SIN_PARQUEADERO'
                                   CHECK (modalidad IN ('PRIVADO', 'COMUNAL', 'MIXTO', 'SIN_PARQUEADERO')),
    horas_max_visitante            integer NOT NULL DEFAULT 4
                                   CHECK (horas_max_visitante BETWEEN 1 AND 72),
    permite_prestamo               boolean NOT NULL DEFAULT false,
    minutos_vigencia_aviso_llegada integer NOT NULL DEFAULT 30
                                   CHECK (minutos_vigencia_aviso_llegada BETWEEN 5 AND 180),
    cobro_activo                   boolean NOT NULL DEFAULT false,
    modo_inicio_cobro              text NOT NULL DEFAULT 'DESDE_FIN_TIEMPO_GRATIS'
                                   CHECK (modo_inicio_cobro IN ('DESDE_FIN_TIEMPO_GRATIS', 'DESDE_INGRESO')),
    unidad_cobro                   text NOT NULL DEFAULT 'HORA_O_FRACCION'
                                   CHECK (unidad_cobro IN ('HORA_O_FRACCION', 'FRACCION_MINUTOS', 'MINUTO')),
    minutos_fraccion               integer CHECK (minutos_fraccion BETWEEN 1 AND 60),
    metodos_permitidos             text[] NOT NULL DEFAULT '{EFECTIVO}'
                                   CHECK (metodos_permitidos <@ ARRAY[
                                       'EFECTIVO', 'WOMPI', 'LLAVE_BRE_B', 'CARGO_A_UNIDAD']::text[]),
    CHECK (unidad_cobro <> 'FRACCION_MINUTOS' OR minutos_fraccion IS NOT NULL)
);
INSERT INTO configuracion_parqueaderos (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_parqueaderos() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_parqueaderos (conjunto_id) VALUES (NEW.id);
    INSERT INTO configuracion_recaudo (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;

-- Tarifas de visitantes por tipo de vehículo, versionadas: cada cambio es una fila
-- nueva y los cobros guardan la tarifa con que se calcularon. Una versión inactiva
-- significa que ese tipo de vehículo deja de pagar desde esa fecha.
CREATE TABLE tarifas_parqueadero_visitante (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    tipo_vehiculo     text NOT NULL CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    activa            boolean NOT NULL,
    minutos_gratis    integer NOT NULL CHECK (minutos_gratis BETWEEN 0 AND 1440),
    valor_hora        integer NOT NULL CHECK (valor_hora >= 0),
    tope_diario       integer CHECK (tope_diario > 0),
    vigente_desde     timestamptz NOT NULL,
    registrada_por_id uuid NOT NULL REFERENCES usuarios (id),
    UNIQUE (id, conjunto_id)
);
CREATE INDEX tarifas_vigencia_idx
    ON tarifas_parqueadero_visitante (conjunto_id, tipo_vehiculo, vigente_desde DESC);

-- Celdas físicas.
CREATE TABLE parqueaderos (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid NOT NULL REFERENCES conjuntos (id),
    codigo                text NOT NULL CHECK (codigo ~ '^[A-Z0-9][A-Z0-9-]{0,19}$'),
    zona                  text NOT NULL CHECK (length(btrim(zona)) > 0),
    tipo_vehiculo         text NOT NULL CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    categoria             text NOT NULL
                          CHECK (categoria IN ('PRIVADO', 'COMUNAL', 'VISITANTE', 'MOVILIDAD_REDUCIDA')),
    -- La celda es una unidad privada con coeficiente propio (unidades.tipo = PARQUEADERO).
    unidad_privada_id     uuid,
    fuera_de_servicio     boolean NOT NULL DEFAULT false,
    motivo_fuera_servicio text,
    activo                boolean NOT NULL DEFAULT true,
    creado_en             timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (unidad_privada_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (conjunto_id, codigo),
    UNIQUE (id, conjunto_id),
    CHECK (unidad_privada_id IS NULL OR categoria = 'PRIVADO'),
    CHECK (NOT fuera_de_servicio OR length(btrim(motivo_fuera_servicio)) > 0)
);
CREATE UNIQUE INDEX parqueaderos_unidad_privada_idx ON parqueaderos (unidad_privada_id)
    WHERE unidad_privada_id IS NOT NULL AND activo;

-- Qué vivienda usa cada celda privada o comunal; conserva el historial.
CREATE TABLE asignaciones_parqueadero (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    parqueadero_id uuid NOT NULL,
    unidad_id      uuid NOT NULL,
    vehiculo_id    uuid REFERENCES vehiculos (id),
    origen         text NOT NULL CHECK (origen IN ('PROPIEDAD', 'ASIGNACION_ADMIN', 'SORTEO')),
    sorteo_id      uuid,
    fecha_inicio   timestamptz NOT NULL,
    -- Fin de la vigencia de una asignación por sorteo; una tarea la cierra al llegar.
    vigente_hasta  date,
    fecha_fin      timestamptz,
    creada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    FOREIGN KEY (parqueadero_id, conjunto_id) REFERENCES parqueaderos (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (fecha_fin IS NULL OR fecha_fin >= fecha_inicio),
    CHECK ((origen = 'SORTEO') = (sorteo_id IS NOT NULL))
);
CREATE UNIQUE INDEX asignaciones_vigente_idx ON asignaciones_parqueadero (parqueadero_id)
    WHERE fecha_fin IS NULL;
CREATE INDEX asignaciones_unidad_idx ON asignaciones_parqueadero (unidad_id) WHERE fecha_fin IS NULL;

-- El residente ofrece su celda para visitantes mientras no la usa.
CREATE TABLE disponibilidades_prestamo (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    parqueadero_id uuid NOT NULL,
    unidad_id      uuid NOT NULL,
    creada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    desde          timestamptz NOT NULL,
    hasta          timestamptz NOT NULL,
    estado         text NOT NULL DEFAULT 'ACTIVA'
                   CHECK (estado IN ('ACTIVA', 'FINALIZADA', 'CANCELADA')),
    terminada_en   timestamptz,
    FOREIGN KEY (parqueadero_id, conjunto_id) REFERENCES parqueaderos (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (hasta > desde),
    CHECK ((estado = 'ACTIVA') = (terminada_en IS NULL))
);
CREATE UNIQUE INDEX prestamos_activos_idx ON disponibilidades_prestamo (parqueadero_id)
    WHERE estado = 'ACTIVA';

-- Ocupación de cada celda. La ocupación abierta (fin nulo) es el estado actual.
CREATE TABLE ocupaciones_parqueadero (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    parqueadero_id     uuid NOT NULL,
    tipo               text NOT NULL CHECK (tipo IN ('RESIDENTE', 'VISITANTE')),
    unidad_id          uuid NOT NULL,
    registro_acceso_id uuid,
    vehiculo_id        uuid REFERENCES vehiculos (id),
    placa              text CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    tipo_vehiculo      text NOT NULL CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    inicio             timestamptz NOT NULL,
    fin_previsto       timestamptz,
    fin                timestamptz,
    registrada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    cerrada_por_id     uuid REFERENCES usuarios (id),
    alerta_excedido_en timestamptz,
    anonimizado_en     timestamptz,
    FOREIGN KEY (parqueadero_id, conjunto_id) REFERENCES parqueaderos (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (registro_acceso_id, conjunto_id) REFERENCES registros_acceso (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK (fin IS NULL OR fin >= inicio),
    CHECK (fin_previsto IS NULL OR fin_previsto > inicio),
    CHECK (tipo <> 'VISITANTE' OR registro_acceso_id IS NOT NULL),
    CHECK (tipo <> 'RESIDENTE' OR vehiculo_id IS NOT NULL),
    CHECK (anonimizado_en IS NOT NULL OR placa IS NOT NULL)
);
CREATE UNIQUE INDEX ocupaciones_abiertas_idx ON ocupaciones_parqueadero (parqueadero_id)
    WHERE fin IS NULL;
CREATE UNIQUE INDEX ocupaciones_acceso_abierto_idx ON ocupaciones_parqueadero (registro_acceso_id)
    WHERE fin IS NULL;
CREATE UNIQUE INDEX ocupaciones_vehiculo_abierto_idx ON ocupaciones_parqueadero (vehiculo_id)
    WHERE fin IS NULL;
CREATE INDEX ocupaciones_conjunto_idx ON ocupaciones_parqueadero (conjunto_id, inicio DESC);
CREATE INDEX ocupaciones_retencion_idx ON ocupaciones_parqueadero (inicio)
    WHERE tipo = 'VISITANTE' AND anonimizado_en IS NULL;

-- Aviso "voy llegando" del residente.
CREATE TABLE avisos_llegada (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    parqueadero_id uuid NOT NULL,
    unidad_id      uuid NOT NULL,
    creado_por_id  uuid NOT NULL REFERENCES usuarios (id),
    hora_estimada  timestamptz NOT NULL,
    vence_en       timestamptz NOT NULL,
    estado         text NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN (
                       'ACTIVO', 'CELDA_LIBERADA', 'CUMPLIDO', 'CANCELADO', 'VENCIDO')),
    -- Si al avisar la celda estaba ocupada por un visitante (alerta prioritaria).
    celda_ocupada  boolean NOT NULL,
    atendido_por_id uuid REFERENCES usuarios (id),
    atendido_en    timestamptz,
    creado_en      timestamptz NOT NULL,
    FOREIGN KEY (parqueadero_id, conjunto_id) REFERENCES parqueaderos (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (vence_en > creado_en)
);
CREATE UNIQUE INDEX avisos_vigentes_idx ON avisos_llegada (parqueadero_id)
    WHERE estado IN ('ACTIVO', 'CELDA_LIBERADA');

-- Sorteo auditable de celdas comunales. Con la semilla cualquiera puede repetirlo.
CREATE TABLE sorteos_parqueaderos (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    realizado_por_id uuid NOT NULL REFERENCES usuarios (id),
    fecha            timestamptz NOT NULL,
    vigencia_hasta   date NOT NULL,
    algoritmo        text NOT NULL,
    semilla          text NOT NULL,
    -- Listas ordenadas tal como entran al algoritmo.
    participantes    jsonb NOT NULL,
    celdas           jsonb NOT NULL,
    -- [{"unidadId": …, "parqueaderoId": …}]
    resultado        jsonb NOT NULL,
    UNIQUE (id, conjunto_id)
);
CREATE INDEX sorteos_conjunto_idx ON sorteos_parqueaderos (conjunto_id, fecha DESC);
ALTER TABLE asignaciones_parqueadero
    ADD FOREIGN KEY (sorteo_id, conjunto_id) REFERENCES sorteos_parqueaderos (id, conjunto_id);

-- Canales de recaudo (sección 6.12). Solo cambian con una solicitud aprobada. Las llaves
-- privadas y los secretos de Wompi están en Secrets Manager; aquí solo su referencia.
CREATE TABLE configuracion_recaudo (
    conjunto_id         uuid PRIMARY KEY REFERENCES conjuntos (id),
    version             integer NOT NULL DEFAULT 0,
    canales_cuotas      text[] NOT NULL DEFAULT '{}'
                        CHECK (canales_cuotas <@ ARRAY['WOMPI', 'LLAVE_BRE_B', 'COMPROBANTE']::text[]),
    wompi_activo        boolean NOT NULL DEFAULT false,
    wompi_modo          text NOT NULL DEFAULT 'PRUEBAS' CHECK (wompi_modo IN ('PRUEBAS', 'PRODUCCION')),
    wompi_llave_publica text,
    wompi_secreto_ref   text,
    -- Últimos caracteres de la llave privada, para identificarla sin revelarla.
    wompi_secreto_pista text,
    breb_activo         boolean NOT NULL DEFAULT false,
    breb_llave          text,
    breb_tipo_llave     text CHECK (breb_tipo_llave IN ('NIT', 'CELULAR', 'CORREO', 'ALFANUMERICA')),
    breb_banco          text,
    breb_titular        text,
    breb_nit_titular    text,
    aprobada_en         timestamptz,
    CHECK (NOT wompi_activo OR (wompi_llave_publica IS NOT NULL AND wompi_secreto_ref IS NOT NULL)),
    CHECK (NOT breb_activo OR (breb_llave IS NOT NULL AND breb_tipo_llave IS NOT NULL
                               AND breb_banco IS NOT NULL AND breb_titular IS NOT NULL))
);
INSERT INTO configuracion_recaudo (conjunto_id) SELECT id FROM conjuntos;

CREATE TRIGGER conjuntos_configuracion_parqueaderos
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_parqueaderos();

-- Turnos de caja de los guardas: cuadre del efectivo recibido.
CREATE TABLE turnos_caja (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    guarda_id          uuid NOT NULL REFERENCES usuarios (id),
    apertura           timestamptz NOT NULL,
    cierre             timestamptz,
    efectivo_esperado  integer CHECK (efectivo_esperado >= 0),
    efectivo_entregado integer CHECK (efectivo_entregado >= 0),
    diferencia         integer,
    observaciones      text,
    recibido_por_id    uuid REFERENCES usuarios (id),
    recibido_en        timestamptz,
    UNIQUE (id, conjunto_id),
    CHECK ((cierre IS NULL) = (efectivo_entregado IS NULL)),
    CHECK ((cierre IS NULL) = (efectivo_esperado IS NULL)),
    CHECK (recibido_por_id IS NULL OR cierre IS NOT NULL),
    CHECK (recibido_por_id IS NULL OR recibido_por_id <> guarda_id)
);
CREATE UNIQUE INDEX turnos_abiertos_idx ON turnos_caja (guarda_id, conjunto_id) WHERE cierre IS NULL;
CREATE INDEX turnos_conjunto_idx ON turnos_caja (conjunto_id, apertura DESC);

-- Cobro de parqueadero de un visitante: se liquida al registrar la salida.
CREATE TABLE cobros_parqueadero (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    anio               integer NOT NULL,
    numero             integer NOT NULL,
    ocupacion_id       uuid NOT NULL UNIQUE,
    unidad_visitada_id uuid NOT NULL,
    placa              text CHECK (placa ~ '^[A-Z0-9]{3,8}$'),
    tipo_vehiculo      text NOT NULL CHECK (tipo_vehiculo IN ('CARRO', 'MOTO', 'BICICLETA')),
    entrada            timestamptz NOT NULL,
    salida             timestamptz NOT NULL,
    minutos_totales    integer NOT NULL CHECK (minutos_totales >= 0),
    minutos_gratis     integer NOT NULL CHECK (minutos_gratis >= 0),
    minutos_cobrados   integer NOT NULL CHECK (minutos_cobrados >= 0),
    tarifa_id          uuid NOT NULL,
    -- Parámetros con que se calculó, para que el comprobante sea reproducible.
    modo_inicio_cobro  text NOT NULL,
    unidad_cobro       text NOT NULL,
    minutos_fraccion   integer,
    valor_calculado    integer NOT NULL CHECK (valor_calculado >= 0),
    valor_final        integer NOT NULL CHECK (valor_final >= 0),
    estado             text NOT NULL CHECK (estado IN (
                           'PENDIENTE', 'PAGADO', 'EXONERADO', 'CARGADO_A_UNIDAD')),
    motivo_exoneracion text,
    resuelto_por_id    uuid REFERENCES usuarios (id),
    resuelto_en        timestamptz,
    -- Cuenta de cobro de la unidad donde se incluye el cargo (Fase 5).
    cuenta_cobro_id    uuid,
    token_comprobante  uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    liquidado_por_id   uuid NOT NULL REFERENCES usuarios (id),
    -- Lo liquidó portería con el vehículo en la salida: al saldarse, se cierra la salida.
    -- Si lo liquidó el anfitrión desde su app, el visitante sigue adentro.
    en_salida          boolean NOT NULL,
    creado_en          timestamptz NOT NULL,
    anonimizado_en     timestamptz,
    FOREIGN KEY (ocupacion_id, conjunto_id) REFERENCES ocupaciones_parqueadero (id, conjunto_id),
    FOREIGN KEY (unidad_visitada_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (tarifa_id, conjunto_id) REFERENCES tarifas_parqueadero_visitante (id, conjunto_id),
    UNIQUE (conjunto_id, anio, numero),
    UNIQUE (id, conjunto_id),
    CHECK (salida >= entrada),
    CHECK (estado <> 'EXONERADO' OR length(btrim(motivo_exoneracion)) > 0),
    CHECK ((estado = 'PENDIENTE') = (resuelto_en IS NULL)),
    CHECK (anonimizado_en IS NOT NULL OR placa IS NOT NULL)
);
CREATE INDEX cobros_conjunto_idx ON cobros_parqueadero (conjunto_id, salida DESC);
CREATE INDEX cobros_cargados_idx ON cobros_parqueadero (unidad_visitada_id)
    WHERE estado = 'CARGADO_A_UNIDAD' AND cuenta_cobro_id IS NULL;

CREATE TABLE pagos_parqueadero (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id              uuid NOT NULL REFERENCES conjuntos (id),
    cobro_id                 uuid NOT NULL,
    metodo                   text NOT NULL CHECK (metodo IN (
                                 'EFECTIVO', 'WOMPI_NEQUI', 'WOMPI_OTRO', 'LLAVE_BRE_B')),
    monto                    integer NOT NULL CHECK (monto > 0),
    -- Referencia que se envía a Wompi (única en todo el sistema).
    referencia               text NOT NULL UNIQUE,
    wompi_transaccion_id     text UNIQUE,
    wompi_modo               text CHECK (wompi_modo IN ('PRUEBAS', 'PRODUCCION')),
    referencia_transferencia text,
    estado                   text NOT NULL CHECK (estado IN (
                                 'PENDIENTE', 'APROBADO', 'POR_CONCILIAR', 'RECHAZADO', 'ANULADO')),
    recibido_por_id          uuid REFERENCES usuarios (id),
    pagado_por_id            uuid REFERENCES usuarios (id),
    turno_caja_id            uuid,
    creado_en                timestamptz NOT NULL,
    actualizado_en           timestamptz NOT NULL,
    FOREIGN KEY (cobro_id, conjunto_id) REFERENCES cobros_parqueadero (id, conjunto_id),
    FOREIGN KEY (turno_caja_id, conjunto_id) REFERENCES turnos_caja (id, conjunto_id),
    CHECK (metodo <> 'EFECTIVO' OR (turno_caja_id IS NOT NULL AND recibido_por_id IS NOT NULL)),
    CHECK (metodo <> 'LLAVE_BRE_B' OR length(btrim(referencia_transferencia)) > 0),
    CHECK (metodo NOT IN ('WOMPI_NEQUI', 'WOMPI_OTRO') OR wompi_modo IS NOT NULL)
);
CREATE INDEX pagos_cobro_idx ON pagos_parqueadero (cobro_id);
CREATE INDEX pagos_turno_idx ON pagos_parqueadero (turno_caja_id) WHERE metodo = 'EFECTIVO';
CREATE INDEX pagos_wompi_pendientes_idx ON pagos_parqueadero (creado_en)
    WHERE estado = 'PENDIENTE';

-- Eventos recibidos de Wompi: bitácora e idempotencia del webhook.
CREATE TABLE eventos_wompi (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    transaccion_id  text NOT NULL,
    estado          text NOT NULL,
    referencia      text,
    checksum        text NOT NULL,
    recibido_en     timestamptz NOT NULL,
    UNIQUE (conjunto_id, transaccion_id, estado)
);

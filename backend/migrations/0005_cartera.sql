-- Fase 5: cartera y recaudo. Conceptos de cobro, tasas de mora con vigencias, tasas de
-- referencia de la Superintendencia Financiera, cuentas de cobro, intereses de mora, pagos
-- de cuotas con su imputación, fondo de imprevistos, extractos bancarios, documentos PDF
-- generados y certificados de cartera (paz y salvo y certificado de deuda).

-- Dígito de verificación (algoritmo de Luhn) de la referencia de pago de cada unidad.
CREATE FUNCTION digito_luhn(numero text) RETURNS integer
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    suma integer := 0;
    digito integer;
    posicion integer;
    largo integer := length(numero);
BEGIN
    FOR posicion IN REVERSE largo..1 LOOP
        digito := substr(numero, posicion, 1)::integer;
        IF (largo - posicion) % 2 = 0 THEN
            digito := digito * 2;
            IF digito > 9 THEN
                digito := digito - 9;
            END IF;
        END IF;
        suma := suma + digito;
    END LOOP;
    RETURN (10 - suma % 10) % 10;
END;
$$;

-- Referencia de pago fija por unidad (consecutivo del conjunto más dígito de Luhn) y estado
-- de cartera. El banco la recibe en el recaudo referenciado y el residente la escribe en la
-- descripción de las transferencias.
ALTER TABLE unidades
    ADD COLUMN referencia_pago text,
    ADD COLUMN estado_cartera text NOT NULL DEFAULT 'AL_DIA'
        CHECK (estado_cartera IN ('AL_DIA', 'EN_MORA'));

CREATE FUNCTION asignar_referencia_pago() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    siguiente integer;
    base text;
BEGIN
    IF NEW.referencia_pago IS NOT NULL THEN
        RETURN NEW;
    END IF;
    INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo)
    VALUES (NEW.conjunto_id, 'REFERENCIA_PAGO', 0, 1)
    ON CONFLICT (conjunto_id, tipo, anio)
        DO UPDATE SET ultimo = consecutivos.ultimo + 1
    RETURNING ultimo INTO siguiente;
    base := lpad(siguiente::text, 6, '0');
    NEW.referencia_pago := base || digito_luhn(base)::text;
    RETURN NEW;
END;
$$;
CREATE TRIGGER unidades_referencia_pago
    BEFORE INSERT ON unidades
    FOR EACH ROW EXECUTE FUNCTION asignar_referencia_pago();

-- Unidades existentes: referencia en el orden en que se crearon.
CREATE FUNCTION completar_referencias_pago() RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    fila record;
    siguiente integer;
    base text;
BEGIN
    FOR fila IN
        SELECT id, conjunto_id FROM unidades WHERE referencia_pago IS NULL
         ORDER BY conjunto_id, creado_en, id
    LOOP
        INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo)
        VALUES (fila.conjunto_id, 'REFERENCIA_PAGO', 0, 1)
        ON CONFLICT (conjunto_id, tipo, anio)
            DO UPDATE SET ultimo = consecutivos.ultimo + 1
        RETURNING ultimo INTO siguiente;
        base := lpad(siguiente::text, 6, '0');
        UPDATE unidades SET referencia_pago = base || digito_luhn(base)::text WHERE id = fila.id;
    END LOOP;
END;
$$;
SELECT completar_referencias_pago();
DROP FUNCTION completar_referencias_pago();
ALTER TABLE unidades
    ALTER COLUMN referencia_pago SET NOT NULL,
    ADD CONSTRAINT unidades_referencia_pago_formato CHECK (referencia_pago ~ '^[0-9]{7,12}$'),
    ADD CONSTRAINT unidades_referencia_pago_unica UNIQUE (conjunto_id, referencia_pago);

-- Reglas de cartera del conjunto (sección CARTERA del motor de configuración). Los valores
-- por defecto son los del README (secciones 6.2, 6.3 y 6.18).
CREATE TABLE configuracion_cartera (
    conjunto_id                 uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Día del mes en que se emiten las cuentas de cobro y día límite de pago.
    dia_emision                 integer NOT NULL DEFAULT 1 CHECK (dia_emision BETWEEN 1 AND 28),
    dia_limite_pago             integer NOT NULL DEFAULT 10 CHECK (dia_limite_pago BETWEEN 1 AND 28),
    -- La tarea programada genera la facturación del mes a partir del día de emisión.
    facturacion_automatica      boolean NOT NULL DEFAULT false,
    -- Porcentaje del presupuesto ordinario que se aporta al fondo de imprevistos (Art. 35).
    porcentaje_fondo_imprevistos numeric(5, 2) NOT NULL DEFAULT 1.00
                                CHECK (porcentaje_fondo_imprevistos >= 1 AND porcentaje_fondo_imprevistos <= 100),
    vigencia_certificado_dias   integer NOT NULL DEFAULT 30
                                CHECK (vigencia_certificado_dias BETWEEN 1 AND 90),
    -- Último día hasta el que se liquidaron intereses de mora (el recálculo corre una vez al día).
    intereses_liquidados_hasta  date,
    CHECK (dia_limite_pago >= dia_emision)
);
INSERT INTO configuracion_cartera (conjunto_id) SELECT id FROM conjuntos;

-- Conceptos de cobro. El FONDO_IMPREVISTOS existe siempre (uno por conjunto) y su valor
-- se calcula con el porcentaje de la configuración sobre los conceptos ordinarios.
CREATE TABLE conceptos_cobro (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id             uuid NOT NULL REFERENCES conjuntos (id),
    nombre                  text NOT NULL CHECK (length(btrim(nombre)) BETWEEN 1 AND 80),
    tipo                    text NOT NULL CHECK (tipo IN (
                                'ORDINARIA', 'EXTRAORDINARIA', 'FONDO_IMPREVISTOS', 'MULTA', 'OTRO')),
    calculo_por_coeficiente boolean NOT NULL,
    -- Presupuesto mensual (por coeficiente) o valor fijo por unidad, en pesos.
    valor_base              bigint CHECK (valor_base >= 0),
    activo                  boolean NOT NULL DEFAULT true,
    creado_en               timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, conjunto_id),
    CHECK ((tipo = 'FONDO_IMPREVISTOS') = (valor_base IS NULL)),
    CHECK (tipo <> 'FONDO_IMPREVISTOS' OR calculo_por_coeficiente)
);
CREATE UNIQUE INDEX conceptos_fondo_idx ON conceptos_cobro (conjunto_id)
    WHERE tipo = 'FONDO_IMPREVISTOS';
CREATE UNIQUE INDEX conceptos_nombre_idx ON conceptos_cobro (conjunto_id, lower(nombre)) WHERE activo;
INSERT INTO conceptos_cobro (conjunto_id, nombre, tipo, calculo_por_coeficiente)
    SELECT id, 'Fondo de imprevistos', 'FONDO_IMPREVISTOS', true FROM conjuntos;

-- Tasa de mora mensual del conjunto, con historial: cada mes se liquida con la vigente.
CREATE TABLE tasas_mora (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    -- Porcentaje mensual (por ejemplo 1.8500 = 1,85 % mensual).
    tasa_mensual      numeric(7, 4) NOT NULL CHECK (tasa_mensual >= 0 AND tasa_mensual < 100),
    vigente_desde     date NOT NULL CHECK (extract(day FROM vigente_desde) = 1),
    registrada_por_id uuid NOT NULL REFERENCES usuarios (id),
    registrada_en     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (conjunto_id, vigente_desde)
);

-- Tasa de referencia certificada por la Superintendencia Financiera (común a la plataforma).
CREATE TABLE tasas_referencia (
    id                            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    vigente_desde                 date NOT NULL,
    vigente_hasta                 date NOT NULL,
    interes_bancario_corriente_ea numeric(7, 4) NOT NULL CHECK (interes_bancario_corriente_ea > 0),
    tasa_usura_ea                 numeric(7, 4) NOT NULL CHECK (tasa_usura_ea > 0),
    -- Tope de mora en propiedad horizontal: 1,5 veces el interés bancario corriente (sin
    -- superar la usura), convertido a tasa mensual.
    tope_mensual_ph               numeric(7, 4) NOT NULL CHECK (tope_mensual_ph > 0),
    fuente                        text NOT NULL CHECK (length(btrim(fuente)) > 0),
    -- Nulo si la cargó la tarea automática desde la fuente oficial.
    registrada_por_id             uuid REFERENCES usuarios (id),
    registrada_en                 timestamptz NOT NULL DEFAULT now(),
    CHECK (vigente_hasta >= vigente_desde),
    EXCLUDE USING gist (daterange(vigente_desde, vigente_hasta, '[]') WITH &&)
);

-- Los PDF que genera el sistema (por ejemplo, en la facturación automática) no tienen autor.
ALTER TABLE archivos ALTER COLUMN subido_por_id DROP NOT NULL;

-- Archivo PDF generado por el sistema (evidencia inmutable: una corrección es una versión nueva).
CREATE TABLE documentos_generados (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id uuid NOT NULL REFERENCES conjuntos (id),
    tipo        text NOT NULL CHECK (tipo IN (
                    'CUENTA_COBRO', 'RECIBO_PAGO', 'FACTURA_SUSCRIPCION', 'PAZ_Y_SALVO',
                    'CERTIFICADO_DEUDA', 'CITACION_DESCARGOS', 'DECISION_SANCION',
                    'INFORME_TRANSPARENCIA', 'INFORME_RECAUDO')),
    entidad_id  uuid NOT NULL,
    version     integer NOT NULL DEFAULT 1 CHECK (version > 0),
    archivo_id  uuid NOT NULL,
    hash_sha256 text NOT NULL CHECK (hash_sha256 ~ '^[0-9a-f]{64}$'),
    generado_en timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (conjunto_id, tipo, entidad_id, version),
    UNIQUE (id, conjunto_id)
);
CREATE FUNCTION documentos_generados_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'documentos_generados es de solo inserción';
END;
$$;
CREATE TRIGGER documentos_generados_solo_insercion
    BEFORE UPDATE OR DELETE ON documentos_generados
    FOR EACH ROW EXECUTE FUNCTION documentos_generados_inmutables();

-- Trabajos de generación de documentos (patrón outbox): se escriben en la transacción del
-- hecho que los origina y un relevo los publica en la cola (SQS) para el worker.
CREATE TABLE trabajos_documento (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id   uuid NOT NULL REFERENCES conjuntos (id),
    tipo          text NOT NULL,
    entidad_id    uuid NOT NULL,
    enviar_correo boolean NOT NULL,
    creado_en     timestamptz NOT NULL,
    publicado_en  timestamptz
);
CREATE INDEX trabajos_documento_pendientes_idx ON trabajos_documento (creado_en)
    WHERE publicado_en IS NULL;

-- Correos con documento adjunto: el despachador lo lee del almacenamiento al enviar.
ALTER TABLE envios_correo
    ADD COLUMN documento_id uuid REFERENCES documentos_generados (id),
    ADD COLUMN adjunto_llave text,
    ADD COLUMN adjunto_nombre text,
    ADD COLUMN entregado_en timestamptz,
    ADD COLUMN detalle_entrega text,
    ADD CONSTRAINT envios_correo_adjunto CHECK ((adjunto_llave IS NULL) = (adjunto_nombre IS NULL));
CREATE INDEX envios_correo_documento_idx ON envios_correo (documento_id) WHERE documento_id IS NOT NULL;
CREATE UNIQUE INDEX envios_correo_mensaje_idx ON envios_correo (ses_message_id)
    WHERE ses_message_id IS NOT NULL;

-- Cuenta de cobro mensual de una unidad.
CREATE TABLE cuentas_cobro (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id          uuid NOT NULL,
    periodo            text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    anio               integer NOT NULL,
    numero             integer NOT NULL,
    fecha_emision      date NOT NULL,
    fecha_vencimiento  date NOT NULL,
    valor_capital      bigint NOT NULL CHECK (valor_capital >= 0),
    -- Intereses de mora causados sobre el capital vencido (suma de intereses_mora).
    valor_interes_mora bigint NOT NULL DEFAULT 0 CHECK (valor_interes_mora >= 0),
    capital_pagado     bigint NOT NULL DEFAULT 0 CHECK (capital_pagado >= 0),
    interes_pagado     bigint NOT NULL DEFAULT 0 CHECK (interes_pagado >= 0),
    valor_total        bigint GENERATED ALWAYS AS (valor_capital + valor_interes_mora) STORED,
    saldo_pendiente    bigint GENERATED ALWAYS AS
                       (valor_capital - capital_pagado + valor_interes_mora - interes_pagado) STORED,
    estado             text NOT NULL CHECK (estado IN ('PENDIENTE', 'PAGO_PARCIAL', 'PAGADA', 'VENCIDA')),
    generada_por_id    uuid REFERENCES usuarios (id),
    creada_en          timestamptz NOT NULL,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (unidad_id, periodo),
    UNIQUE (conjunto_id, anio, numero),
    UNIQUE (id, conjunto_id),
    CHECK (fecha_vencimiento >= fecha_emision),
    CHECK (capital_pagado <= valor_capital),
    CHECK (interes_pagado <= valor_interes_mora),
    CHECK ((estado = 'PAGADA') = (capital_pagado = valor_capital AND interes_pagado = valor_interes_mora))
);
CREATE INDEX cuentas_conjunto_periodo_idx ON cuentas_cobro (conjunto_id, periodo);
CREATE INDEX cuentas_con_saldo_idx ON cuentas_cobro (unidad_id, fecha_vencimiento)
    WHERE estado <> 'PAGADA';

-- Desglose de la cuenta por concepto (o por cargo de parqueadero de un visitante).
CREATE TABLE cuenta_cobro_items (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cuenta_cobro_id      uuid NOT NULL REFERENCES cuentas_cobro (id),
    concepto_cobro_id    uuid REFERENCES conceptos_cobro (id),
    cobro_parqueadero_id uuid UNIQUE REFERENCES cobros_parqueadero (id),
    descripcion          text NOT NULL,
    valor                bigint NOT NULL CHECK (valor >= 0),
    CHECK ((concepto_cobro_id IS NULL) <> (cobro_parqueadero_id IS NULL))
);
CREATE INDEX items_cuenta_idx ON cuenta_cobro_items (cuenta_cobro_id);

ALTER TABLE cobros_parqueadero
    ADD FOREIGN KEY (cuenta_cobro_id) REFERENCES cuentas_cobro (id);

-- Intereses de mora de una cuenta por mes de causación. Los de meses cerrados no se
-- recalculan: cambiar la tasa no altera los intereses ya causados.
CREATE TABLE intereses_mora (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cuenta_cobro_id    uuid NOT NULL REFERENCES cuentas_cobro (id),
    periodo            text NOT NULL CHECK (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    dias_mora          integer NOT NULL CHECK (dias_mora BETWEEN 0 AND 31),
    -- Suma diaria del capital vencido (pesos × días), base exacta del cálculo.
    capital_dias       bigint NOT NULL CHECK (capital_dias >= 0),
    tasa_conjunto      numeric(7, 4),
    tasa_referencia_id uuid REFERENCES tasas_referencia (id),
    tope_mensual       numeric(7, 4),
    tasa_aplicada      numeric(7, 4) NOT NULL CHECK (tasa_aplicada >= 0),
    valor              bigint NOT NULL CHECK (valor >= 0),
    cerrado            boolean NOT NULL DEFAULT false,
    calculado_en       timestamptz NOT NULL,
    UNIQUE (cuenta_cobro_id, periodo)
);

-- Pago de cuotas de administración.
CREATE TABLE pagos_cuota (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id            uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id              uuid NOT NULL,
    -- Cuenta que el residente quiso pagar (la imputación sigue la regla de antigüedad).
    cuenta_cobro_id        uuid,
    registrado_por_id      uuid REFERENCES usuarios (id),
    monto                  bigint NOT NULL CHECK (monto > 0),
    canal                  text NOT NULL CHECK (canal IN (
                               'WOMPI', 'LLAVE_BRE_B', 'COMPROBANTE', 'EFECTIVO', 'RECAUDO_BANCARIO')),
    metodo                 text NOT NULL CHECK (metodo IN (
                               'PSE', 'NEQUI', 'DAVIPLATA', 'TARJETA', 'BRE_B', 'TRANSFERENCIA',
                               'CONSIGNACION', 'EFECTIVO', 'OTRO')),
    referencia             text,
    comprobante_archivo_id uuid,
    estado                 text NOT NULL CHECK (estado IN (
                               'PENDIENTE_PASARELA', 'EN_REVISION', 'APROBADO', 'RECHAZADO', 'ANULADO')),
    movimiento_bancario_id uuid UNIQUE,
    observacion_admin      text,
    fecha_pago             date NOT NULL,
    proveedor_externo      text,
    id_externo             text UNIQUE,
    -- Referencia enviada a Wompi (única en todo el sistema).
    referencia_pasarela    text UNIQUE,
    wompi_modo             text CHECK (wompi_modo IN ('PRUEBAS', 'PRODUCCION')),
    resuelto_por_id        uuid REFERENCES usuarios (id),
    resuelto_en            timestamptz,
    anio_recibo            integer,
    numero_recibo          integer,
    creado_en              timestamptz NOT NULL,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    FOREIGN KEY (cuenta_cobro_id, conjunto_id) REFERENCES cuentas_cobro (id, conjunto_id),
    FOREIGN KEY (comprobante_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (conjunto_id, anio_recibo, numero_recibo),
    UNIQUE (id, conjunto_id),
    CHECK (estado <> 'RECHAZADO' OR length(btrim(observacion_admin)) > 0),
    CHECK ((estado = 'APROBADO') = (numero_recibo IS NOT NULL)),
    CHECK ((anio_recibo IS NULL) = (numero_recibo IS NULL)),
    CHECK (canal <> 'COMPROBANTE' OR comprobante_archivo_id IS NOT NULL),
    CHECK (canal <> 'LLAVE_BRE_B' OR length(btrim(referencia)) > 0),
    CHECK (canal <> 'WOMPI' OR (referencia_pasarela IS NOT NULL AND wompi_modo IS NOT NULL))
);
CREATE INDEX pagos_cuota_unidad_idx ON pagos_cuota (unidad_id, creado_en DESC);
CREATE INDEX pagos_cuota_revision_idx ON pagos_cuota (conjunto_id, creado_en) WHERE estado = 'EN_REVISION';
CREATE INDEX pagos_cuota_pasarela_idx ON pagos_cuota (creado_en) WHERE estado = 'PENDIENTE_PASARELA';

-- Cómo se imputó cada pago: primero intereses, luego capital, de la cuenta más antigua a la
-- más reciente. Lo que un pago aprobado no alcanzó a imputar es saldo a favor de la unidad.
CREATE TABLE aplicaciones_pago (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pago_id         uuid NOT NULL REFERENCES pagos_cuota (id),
    cuenta_cobro_id uuid NOT NULL REFERENCES cuentas_cobro (id),
    monto_interes   bigint NOT NULL CHECK (monto_interes >= 0),
    monto_capital   bigint NOT NULL CHECK (monto_capital >= 0),
    -- Fecha desde la que el abono deja de causar intereses.
    fecha           date NOT NULL,
    creada_en       timestamptz NOT NULL,
    CHECK (monto_interes + monto_capital > 0)
);
CREATE INDEX aplicaciones_pago_idx ON aplicaciones_pago (pago_id);
CREATE INDEX aplicaciones_cuenta_idx ON aplicaciones_pago (cuenta_cobro_id);

-- Fondo de imprevistos (Art. 35 Ley 675). El saldo es la suma de los movimientos.
CREATE TABLE movimientos_fondo (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    fondo              text NOT NULL DEFAULT 'IMPREVISTOS' CHECK (fondo IN ('IMPREVISTOS')),
    tipo               text NOT NULL CHECK (tipo IN ('APORTE', 'USO', 'RENDIMIENTO', 'AJUSTE')),
    -- Positivo entra al fondo; negativo sale.
    valor              bigint NOT NULL CHECK (valor <> 0),
    fecha              date NOT NULL,
    descripcion        text NOT NULL CHECK (length(btrim(descripcion)) > 0),
    cuenta_cobro_id    uuid REFERENCES cuentas_cobro (id),
    -- Egreso que soporta el uso (Fase 7) y su soporte.
    egreso_id          uuid,
    soporte_archivo_id uuid,
    acta_documento_id  uuid,
    registrado_por_id  uuid REFERENCES usuarios (id),
    registrado_en      timestamptz NOT NULL,
    FOREIGN KEY (acta_documento_id, conjunto_id) REFERENCES documentos (id, conjunto_id),
    FOREIGN KEY (soporte_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    CHECK (tipo <> 'USO' OR (valor < 0 AND acta_documento_id IS NOT NULL AND soporte_archivo_id IS NOT NULL)),
    CHECK (tipo NOT IN ('APORTE', 'RENDIMIENTO') OR valor > 0),
    CHECK (tipo <> 'APORTE' OR cuenta_cobro_id IS NOT NULL)
);
CREATE UNIQUE INDEX movimientos_fondo_aporte_idx ON movimientos_fondo (cuenta_cobro_id)
    WHERE tipo = 'APORTE';
CREATE INDEX movimientos_fondo_conjunto_idx ON movimientos_fondo (conjunto_id, fecha DESC);

-- Extractos bancarios importados para conciliar.
CREATE TABLE importaciones_extracto (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id     uuid NOT NULL REFERENCES conjuntos (id),
    formato         text NOT NULL CHECK (formato IN (
                        'BANCOLOMBIA', 'DAVIVIENDA', 'GENERICO_CSV', 'RECAUDO_REFERENCIADO')),
    banco           text NOT NULL,
    archivo_id      uuid NOT NULL,
    lineas          integer NOT NULL CHECK (lineas >= 0),
    nuevas          integer NOT NULL CHECK (nuevas >= 0),
    conciliadas     integer NOT NULL CHECK (conciliadas >= 0),
    importado_por_id uuid NOT NULL REFERENCES usuarios (id),
    importado_en    timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id),
    UNIQUE (id, conjunto_id)
);

CREATE TABLE movimientos_bancarios (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL REFERENCES conjuntos (id),
    importacion_id   uuid NOT NULL,
    fecha            date NOT NULL,
    -- Solo se guardan los créditos (entradas de dinero), en pesos.
    valor            bigint NOT NULL CHECK (valor > 0),
    descripcion      text NOT NULL,
    referencia       text,
    banco            text NOT NULL,
    formato          text NOT NULL,
    referencia_unidad text,
    -- Identifica la línea para no importarla dos veces (incluye su repetición en el archivo).
    huella           text NOT NULL,
    conciliado       boolean NOT NULL DEFAULT false,
    FOREIGN KEY (importacion_id, conjunto_id) REFERENCES importaciones_extracto (id, conjunto_id),
    UNIQUE (conjunto_id, huella),
    UNIQUE (id, conjunto_id)
);
CREATE INDEX movimientos_pendientes_idx ON movimientos_bancarios (conjunto_id, fecha)
    WHERE NOT conciliado;
ALTER TABLE pagos_cuota
    ADD FOREIGN KEY (movimiento_bancario_id, conjunto_id)
        REFERENCES movimientos_bancarios (id, conjunto_id);

-- Paz y salvo y certificado de deuda (sección 6.18).
CREATE TABLE certificados_cartera (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id         uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id           uuid NOT NULL,
    tipo                text NOT NULL CHECK (tipo IN ('PAZ_Y_SALVO', 'CERTIFICADO_DEUDA')),
    estado              text NOT NULL CHECK (estado IN ('SOLICITADO', 'EMITIDO', 'RECHAZADO', 'ANULADO')),
    solicitado_por_id   uuid NOT NULL REFERENCES usuarios (id),
    solicitado_en       timestamptz NOT NULL,
    fecha_corte         date,
    datos               jsonb,
    firmado_por_id      uuid REFERENCES usuarios (id),
    emitido_en          timestamptz,
    codigo_verificacion text UNIQUE,
    vigente_hasta       date,
    motivo_rechazo      text,
    anulado_en          timestamptz,
    motivo_anulacion    text,
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (id, conjunto_id),
    CHECK ((estado IN ('EMITIDO', 'ANULADO')) = (codigo_verificacion IS NOT NULL)),
    CHECK ((codigo_verificacion IS NULL) = (fecha_corte IS NULL)),
    CHECK ((codigo_verificacion IS NULL) = (firmado_por_id IS NULL)),
    CHECK ((estado = 'ANULADO') = (anulado_en IS NOT NULL)),
    CHECK (estado <> 'RECHAZADO' OR length(btrim(motivo_rechazo)) > 0)
);
CREATE INDEX certificados_unidad_idx ON certificados_cartera (unidad_id, solicitado_en DESC);

-- Configuración, fondo e intereses para los conjuntos que se creen desde ahora.
CREATE FUNCTION crear_configuracion_cartera() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_cartera (conjunto_id) VALUES (NEW.id);
    INSERT INTO conceptos_cobro (conjunto_id, nombre, tipo, calculo_por_coeficiente)
    VALUES (NEW.id, 'Fondo de imprevistos', 'FONDO_IMPREVISTOS', true);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_cartera
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_cartera();

-- Fase 11: facturación electrónica real con el proveedor tecnológico Factus (README, 6.22).
-- Cada conjunto factura con su NIT, su resolución de numeración y sus propias credenciales
-- de Factus, guardadas en Secrets Manager (aquí solo la referencia y una pista). El worker
-- envía cada factura fuera de transacción, reintenta los fallos temporales y guarda el
-- número, el CUFE y los enlaces que devuelve la DIAN. Una factura aceptada se anula con una
-- nota crédito.

ALTER TABLE configuracion_contable
    ADD COLUMN factus_modo               text CHECK (factus_modo IN ('PRUEBAS', 'PRODUCCION')),
    ADD COLUMN factus_secreto_ref        text,
    ADD COLUMN factus_secreto_pista      text,
    -- Rangos de numeración de Factus; si se omiten, Factus usa el único rango activo.
    ADD COLUMN factus_rango_factura      integer CHECK (factus_rango_factura > 0),
    ADD COLUMN factus_rango_nota_credito integer CHECK (factus_rango_nota_credito > 0),
    ADD CHECK ((factus_secreto_ref IS NULL) = (factus_modo IS NULL)),
    ADD CHECK ((factus_secreto_ref IS NULL) = (factus_secreto_pista IS NULL));

ALTER TABLE facturas_electronicas DROP CONSTRAINT facturas_electronicas_estado_check;

ALTER TABLE facturas_electronicas
    ADD CHECK (estado IN ('PENDIENTE', 'ENVIADA', 'ACEPTADA', 'RECHAZADA', 'ANULADA')),
    ADD UNIQUE (id, conjunto_id),
    -- Lo que se factura y cómo se pagó (para el ítem y el medio de pago de la factura).
    ADD COLUMN descripcion       text CHECK (length(btrim(descripcion)) BETWEEN 1 AND 200),
    ADD COLUMN medio_pago        text NOT NULL DEFAULT 'NO_DEFINIDO' CHECK (medio_pago IN (
                                     'EFECTIVO', 'TRANSFERENCIA', 'NO_DEFINIDO', 'OTRO')),
    -- reference_code enviado a Factus: cambia solo cuando se reenvía una rechazada.
    ADD COLUMN referencia        text UNIQUE,
    ADD COLUMN reenvios          integer NOT NULL DEFAULT 0 CHECK (reenvios >= 0),
    ADD COLUMN modo              text CHECK (modo IN ('PRUEBAS', 'PRODUCCION')),
    ADD COLUMN numero            text,
    ADD COLUMN url_publica       text,
    ADD COLUMN qr_url            text,
    ADD COLUMN validada_en       timestamptz,
    -- Ciclo de envío: el worker toma la factura (tomada_en), la envía y la suelta.
    ADD COLUMN intentos          integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    ADD COLUMN proximo_intento   timestamptz,
    ADD COLUMN tomada_en         timestamptz,
    ADD COLUMN ultimo_error      text,
    ADD COLUMN actualizada_en    timestamptz,
    ADD COLUMN anulada_en        timestamptz,
    ADD CHECK (estado <> 'ACEPTADA' OR (cufe IS NOT NULL AND numero IS NOT NULL)),
    ADD CHECK (estado <> 'ANULADA' OR anulada_en IS NOT NULL);

-- Las facturas registradas antes de esta fase describen su origen.
UPDATE facturas_electronicas f
   SET descripcion = 'Parqueadero visitante ' || c.anio || '-' || c.numero
  FROM cobros_parqueadero c
 WHERE f.origen = 'COBRO_PARQUEADERO' AND c.id = f.origen_id AND f.descripcion IS NULL;
UPDATE facturas_electronicas f
   SET descripcion = left('Reserva ' || z.nombre || ' ' || to_char(r.fecha_reserva, 'DD/MM/YYYY'),
                          200)
  FROM reservas_zona r JOIN zonas_comunes z ON z.id = r.zona_comun_id
 WHERE f.origen = 'RESERVA_ZONA' AND r.id = f.origen_id AND f.descripcion IS NULL;
UPDATE facturas_electronicas SET descripcion = 'Ingreso gravado' WHERE descripcion IS NULL;
UPDATE facturas_electronicas SET referencia = 'TC-FE-' || replace(id::text, '-', '');
ALTER TABLE facturas_electronicas
    ALTER COLUMN descripcion SET NOT NULL,
    ALTER COLUMN referencia SET NOT NULL;

DROP INDEX facturas_pendientes_idx;
CREATE INDEX facturas_por_enviar_idx ON facturas_electronicas (proximo_intento NULLS FIRST, creada_en)
    WHERE estado IN ('PENDIENTE', 'ENVIADA');

-- Nota crédito que anula una factura aceptada (o enviada) ante la DIAN.
CREATE TABLE notas_credito_electronicas (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    factura_id        uuid NOT NULL UNIQUE,
    -- Código de corrección de la DIAN; 2 es "Anulación de factura electrónica".
    codigo_correccion text NOT NULL CHECK (codigo_correccion IN ('1', '2', '3', '4', '5', '6')),
    motivo            text NOT NULL CHECK (length(btrim(motivo)) BETWEEN 5 AND 500),
    referencia        text NOT NULL UNIQUE,
    reenvios          integer NOT NULL DEFAULT 0 CHECK (reenvios >= 0),
    estado            text NOT NULL CHECK (estado IN (
                          'PENDIENTE', 'ENVIADA', 'ACEPTADA', 'RECHAZADA')),
    modo              text CHECK (modo IN ('PRUEBAS', 'PRODUCCION')),
    numero            text,
    cufe              text,
    url_publica       text,
    respuesta         jsonb,
    validada_en       timestamptz,
    intentos          integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    proximo_intento   timestamptz,
    tomada_en         timestamptz,
    ultimo_error      text,
    -- NULL cuando la genera el sistema (por ejemplo, al cancelar una reserva).
    solicitada_por_id uuid REFERENCES usuarios (id),
    creada_en         timestamptz NOT NULL,
    actualizada_en    timestamptz,
    FOREIGN KEY (factura_id, conjunto_id) REFERENCES facturas_electronicas (id, conjunto_id),
    CHECK (estado <> 'ACEPTADA' OR (cufe IS NOT NULL AND numero IS NOT NULL))
);
CREATE INDEX notas_credito_por_enviar_idx
    ON notas_credito_electronicas (proximo_intento NULLS FIRST, creada_en)
    WHERE estado IN ('PENDIENTE', 'ENVIADA');

-- El adquiriente se identifica por tipo de persona y tipo de documento (tabla de la DIAN).
UPDATE facturas_electronicas
   SET adquiriente = adquiriente || '{"tipo": "PERSONA_NATURAL", "tipoDocumento": "CC"}'::jsonb
 WHERE adquiriente ->> 'tipo' = 'IDENTIFICADO';

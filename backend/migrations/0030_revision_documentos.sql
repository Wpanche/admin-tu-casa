-- Revisión del módulo de documentos, archivos y notificaciones.

-- 1. Generación de documentos idempotente. Un trabajo pasa a PROCESADO en la misma transacción
-- que crea el documento; el worker y el relevo en línea lo bloquean y no lo repiten si ya está
-- procesado (un mensaje de SQS duplicado o un relevo que se cayó antes de confirmar ya no
-- generan dos versiones ni dos correos). Un fallo (en línea o en el worker) suma un intento y
-- deja el trabajo sin publicar hasta su siguiente intento (espera exponencial); el relevo lo
-- retoma entonces. Al agotar los intentos queda FALLIDO sin bloquear a los demás.
ALTER TABLE trabajos_documento
    ADD COLUMN estado text NOT NULL DEFAULT 'PENDIENTE'
        CHECK (estado IN ('PENDIENTE', 'PROCESADO', 'FALLIDO')),
    ADD COLUMN procesado_en timestamptz,
    ADD COLUMN intentos integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    ADD COLUMN siguiente_intento_en timestamptz,
    ADD COLUMN ultimo_error text;
-- Los ya publicados con su documento generado después (o publicados hace más de 14 días, la
-- retención máxima de SQS: ya no hay mensaje en vuelo) se dan por procesados. Los publicados
-- recientes sin documento los procesa el worker cuando llegue su mensaje.
UPDATE trabajos_documento t
   SET estado = 'PROCESADO', procesado_en = t.publicado_en
 WHERE t.publicado_en IS NOT NULL
   AND (t.publicado_en < now() - interval '14 days'
        OR EXISTS (SELECT 1 FROM documentos_generados d
                    WHERE d.conjunto_id = t.conjunto_id AND d.tipo = t.tipo
                      AND d.entidad_id = t.entidad_id AND d.generado_en >= t.creado_en));
ALTER TABLE trabajos_documento
    ADD CONSTRAINT trabajos_documento_procesado_check
        CHECK ((estado = 'PROCESADO') = (procesado_en IS NOT NULL));
DROP INDEX trabajos_documento_pendientes_idx;
CREATE INDEX trabajos_documento_pendientes_idx ON trabajos_documento (creado_en)
    WHERE estado = 'PENDIENTE' AND publicado_en IS NULL;

-- 2. Despacho de correos fuera de transacción. El despachador toma un lote (ENVIANDO con
-- ``tomado_en``) y confirma; envía sin transacción abierta y cierra cada correo en la suya.
-- Un fallo programa el siguiente intento con espera exponencial; un ENVIANDO abandonado (el
-- proceso se cayó) vuelve a tomarse pasado un tiempo. SUPRIMIDO: el destinatario está en la
-- lista de supresión. DESCARTADO: el conjunto quedó inactivo con el correo en cola.
-- ``depurado_en``: pasada la retención se vacían el asunto y el cuerpo (se conservan el
-- estado, el destinatario, el tipo y las fechas como evidencia del envío).
ALTER TABLE envios_correo DROP CONSTRAINT envios_correo_estado_check;
ALTER TABLE envios_correo
    ADD CONSTRAINT envios_correo_estado_check CHECK (estado IN (
        'EN_COLA', 'ENVIANDO', 'ENVIADO', 'ENTREGADO', 'REBOTADO', 'QUEJA', 'FALLIDO',
        'SUPRIMIDO', 'DESCARTADO')),
    ADD COLUMN tomado_en timestamptz,
    ADD COLUMN siguiente_intento_en timestamptz,
    ADD COLUMN depurado_en timestamptz,
    ADD CONSTRAINT envios_correo_tomado_check CHECK ((estado = 'ENVIANDO') = (tomado_en IS NOT NULL));
DROP INDEX envios_correo_cola_idx;
CREATE INDEX envios_correo_cola_idx ON envios_correo (creado_en)
    WHERE estado IN ('EN_COLA', 'ENVIANDO');
CREATE INDEX envios_correo_depuracion_idx ON envios_correo (creado_en) WHERE depurado_en IS NULL;
-- Los que siguen en cola de conjuntos inactivos nunca se iban a enviar.
UPDATE envios_correo e
   SET estado = 'DESCARTADO', ultimo_error = 'Conjunto inactivo', actualizado_en = now()
 WHERE e.estado = 'EN_COLA' AND e.conjunto_id IS NOT NULL AND e.tipo <> 'FACTURA_SUSCRIPCION'
   AND EXISTS (SELECT 1 FROM conjuntos c WHERE c.id = e.conjunto_id AND NOT c.activo);

-- 3. Lista de supresión: un rebote permanente o una queja impiden volver a escribirle a esa
-- dirección (protege la reputación del remitente en SES). Los rebotes transitorios no cuentan.
-- La dirección se guarda normalizada (minúsculas y sin espacios). El ADMIN o el SUPER_ADMIN la
-- quitan cuando la persona corrige su correo.
CREATE TABLE correos_suprimidos (
    destinatario citext PRIMARY KEY
                 CHECK (destinatario::text = lower(btrim(destinatario::text))
                        AND length(destinatario::text) BETWEEN 3 AND 320),
    motivo       text NOT NULL CHECK (motivo IN ('REBOTE', 'QUEJA')),
    detalle      text,
    suprimido_en timestamptz NOT NULL
);
INSERT INTO correos_suprimidos (destinatario, motivo, detalle, suprimido_en)
SELECT DISTINCT ON (lower(btrim(destinatario::text)))
       lower(btrim(destinatario::text)),
       CASE WHEN estado = 'QUEJA' THEN 'QUEJA' ELSE 'REBOTE' END,
       left(detalle_entrega, 500),
       actualizado_en
  FROM envios_correo
 WHERE estado = 'QUEJA' OR (estado = 'REBOTADO' AND detalle_entrega LIKE 'Permanent%')
 ORDER BY lower(btrim(destinatario::text)), actualizado_en DESC
ON CONFLICT DO NOTHING;

-- 4. Avisos push (bandeja de salida). La petición solo encola el aviso en su transacción (si se
-- revierte, no sale nada); un despachador lo envía sin transacción abierta, con concurrencia
-- acotada y reintentos con espera exponencial, y borra las suscripciones que el servicio de
-- push da por caducadas (404/410). Sin entrega por push, el aviso sale por correo si lo admite.
CREATE TABLE avisos_push (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id           uuid NOT NULL REFERENCES usuarios (id),
    conjunto_id          uuid REFERENCES conjuntos (id),
    tipo                 text NOT NULL,
    aviso                jsonb NOT NULL,
    estado               text NOT NULL DEFAULT 'PENDIENTE'
                         CHECK (estado IN ('PENDIENTE', 'ENVIADO', 'RESPALDO', 'FALLIDO',
                                           'DESCARTADO')),
    intentos             integer NOT NULL DEFAULT 0 CHECK (intentos >= 0),
    siguiente_intento_en timestamptz NOT NULL,
    tomado_en            timestamptz,
    ultimo_error         text,
    creado_en            timestamptz NOT NULL,
    cerrado_en           timestamptz,
    CHECK ((estado = 'PENDIENTE') = (cerrado_en IS NULL))
);
CREATE INDEX avisos_push_pendientes_idx ON avisos_push (siguiente_intento_en)
    WHERE estado = 'PENDIENTE';
CREATE INDEX avisos_push_purga_idx ON avisos_push (cerrado_en) WHERE estado <> 'PENDIENTE';
CREATE INDEX avisos_push_usuario_idx ON avisos_push (usuario_id);

-- 5. Suscripciones push de cuentas deshabilitadas: ya no deben recibir avisos.
DELETE FROM suscripciones_push s USING usuarios u WHERE u.id = s.usuario_id AND NOT u.activo;

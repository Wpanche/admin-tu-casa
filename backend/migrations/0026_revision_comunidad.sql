-- Revisión del módulo de comunidad: reservas, convivencia, PQRS, pólizas y mantenimientos.

-- 1. Reservas: el recaudo del alquiler y su devolución quedan con fecha fija.
--    ``pagada_en`` es el momento en que la administración confirmó el pago: la exportación
--    contable registra el ingreso en ese mes aunque la reserva se cancele después.
--    ``reembolsada_en`` (con valor y responsable) es la devolución al cancelar una reserva
--    pagada: la exportación la registra en el mes de la cancelación.
ALTER TABLE reservas_zona
    ADD COLUMN pagada_en          timestamptz,
    ADD COLUMN reembolsada_en     timestamptz,
    ADD COLUMN reembolso_valor    bigint CHECK (reembolso_valor > 0),
    ADD COLUMN reembolsada_por_id uuid REFERENCES usuarios (id);

-- Reservas pagadas antes de esta revisión: la confirmación quedó en la bitácora de auditoría
-- (si no, se usa la última actualización de las que siguen confirmadas).
UPDATE reservas_zona r
   SET pagada_en = COALESCE(
           (SELECT min(a.creado_en) FROM audit_log a
             WHERE a.entidad = 'reserva_zona' AND a.accion = 'RESERVA_CONFIRMADA'
               AND a.entidad_id = r.id::text),
           CASE WHEN r.estado = 'CONFIRMADA' THEN r.actualizada_en END)
 WHERE r.valor > 0 AND r.estado IN ('CONFIRMADA', 'CANCELADA');
-- Una reserva pagada que ya se canceló se devolvió al cancelarla.
UPDATE reservas_zona
   SET reembolsada_en = actualizada_en, reembolso_valor = valor, reembolsada_por_id = resuelta_por_id
 WHERE estado = 'CANCELADA' AND pagada_en IS NOT NULL;

ALTER TABLE reservas_zona
    ADD CONSTRAINT reservas_pagada_con_valor CHECK (pagada_en IS NULL OR valor > 0),
    ADD CONSTRAINT reservas_reembolso_completo CHECK (
        (reembolsada_en IS NULL) = (reembolso_valor IS NULL)
        AND (reembolsada_en IS NULL OR (estado = 'CANCELADA' AND pagada_en IS NOT NULL))),
    ADD CONSTRAINT reservas_reembolso_tope CHECK (reembolso_valor IS NULL OR reembolso_valor <= valor);
CREATE INDEX reservas_pagadas_idx ON reservas_zona (conjunto_id, pagada_en) WHERE pagada_en IS NOT NULL;
CREATE INDEX reservas_reembolsadas_idx ON reservas_zona (conjunto_id, reembolsada_en)
    WHERE reembolsada_en IS NOT NULL;
CREATE INDEX reservas_pendientes_idx ON reservas_zona (creada_en) WHERE estado = 'PENDIENTE_PAGO';

-- 2. Reglas generales de reservas del conjunto (sección ZONAS_COMUNES).
CREATE TABLE configuracion_zonas (
    conjunto_id                 uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Horas que una reserva puede esperar el pago o la aprobación antes de vencerse.
    horas_vencimiento_pendiente integer NOT NULL DEFAULT 48
                                CHECK (horas_vencimiento_pendiente BETWEEN 1 AND 720),
    -- Reservas activas (pendientes o confirmadas, aún por usar) por unidad en una misma zona.
    max_reservas_activas        integer NOT NULL DEFAULT 2
                                CHECK (max_reservas_activas BETWEEN 1 AND 50)
);
INSERT INTO configuracion_zonas (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_zonas() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_zonas (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_zonas
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_zonas();

-- 3. Convivencia: la multa y los días de restricción se copian de la conducta al abrir el
--    proceso; editar la conducta después no cambia los procesos ya abiertos. Los procesos
--    anteriores toman los valores actuales de su conducta.
ALTER TABLE procesos_sancion
    ADD COLUMN multa_conducta            bigint CHECK (multa_conducta >= 0),
    ADD COLUMN dias_restriccion_conducta integer CHECK (dias_restriccion_conducta BETWEEN 0 AND 365);
UPDATE procesos_sancion p
   SET multa_conducta = c.valor_multa, dias_restriccion_conducta = c.dias_restriccion
  FROM conductas_sancionables c
 WHERE c.id = p.conducta_id;
ALTER TABLE procesos_sancion
    ALTER COLUMN multa_conducta SET NOT NULL,
    ALTER COLUMN dias_restriccion_conducta SET NOT NULL;

-- Los consejeros que residen en la unidad del proceso no votan; el expediente lo deja escrito.
ALTER TABLE actuaciones_sancion DROP CONSTRAINT actuaciones_sancion_tipo_check,
    ADD CONSTRAINT actuaciones_sancion_tipo_check CHECK (tipo IN (
        'APERTURA', 'CITACION', 'DESCARGOS', 'PRUEBA', 'DECISION', 'RECURSO',
        'DECISION_RECURSO', 'ARCHIVO', 'FIRMEZA', 'IMPEDIMENTO'));

-- 4. Pólizas: la renovación es explícita (``reemplaza_a_id``) y el mismo número puede tener
--    otra vigencia. Una póliza reemplazada deja de contar en el tablero y de alertar.
ALTER TABLE polizas
    ADD COLUMN reemplaza_a_id uuid,
    ADD CONSTRAINT polizas_id_conjunto_key UNIQUE (id, conjunto_id),
    DROP CONSTRAINT polizas_conjunto_id_aseguradora_numero_key,
    ADD CONSTRAINT polizas_vigencia_key UNIQUE (conjunto_id, aseguradora, numero, inicio),
    ADD CONSTRAINT polizas_reemplaza_fk FOREIGN KEY (reemplaza_a_id, conjunto_id)
        REFERENCES polizas (id, conjunto_id),
    ADD CONSTRAINT polizas_reemplaza_otra CHECK (reemplaza_a_id <> id);
-- Cada póliza se renueva una sola vez.
CREATE UNIQUE INDEX polizas_reemplaza_idx ON polizas (reemplaza_a_id) WHERE reemplaza_a_id IS NOT NULL;

-- 5. Aislamiento por conjunto (§4.4.5): los mensajes de PQRS y las actuaciones de convivencia
--    llevan el conjunto y sus adjuntos deben ser del mismo conjunto.
ALTER TABLE pqrs_mensajes ADD COLUMN conjunto_id uuid;
UPDATE pqrs_mensajes m SET conjunto_id = p.conjunto_id FROM pqrs p WHERE p.id = m.pqrs_id;
ALTER TABLE pqrs_mensajes
    ALTER COLUMN conjunto_id SET NOT NULL,
    ADD CONSTRAINT pqrs_mensajes_pqrs_conjunto_fk FOREIGN KEY (pqrs_id, conjunto_id)
        REFERENCES pqrs (id, conjunto_id),
    ADD CONSTRAINT pqrs_mensajes_adjunto_conjunto_fk FOREIGN KEY (adjunto_archivo_id, conjunto_id)
        REFERENCES archivos (id, conjunto_id) NOT VALID;

ALTER TABLE actuaciones_sancion ADD COLUMN conjunto_id uuid;
UPDATE actuaciones_sancion a SET conjunto_id = p.conjunto_id
  FROM procesos_sancion p WHERE p.id = a.proceso_id;
ALTER TABLE actuaciones_sancion
    ALTER COLUMN conjunto_id SET NOT NULL,
    ADD CONSTRAINT actuaciones_proceso_conjunto_fk FOREIGN KEY (proceso_id, conjunto_id)
        REFERENCES procesos_sancion (id, conjunto_id),
    ADD CONSTRAINT actuaciones_adjunto_conjunto_fk FOREIGN KEY (adjunto_archivo_id, conjunto_id)
        REFERENCES archivos (id, conjunto_id) NOT VALID;

-- Las llaves de los adjuntos se crean sin revisar las filas existentes (NOT VALID) para no
-- romper la migración si hubiera un adjunto de otro conjunto; se validan si no hay ninguno.
-- Las filas nuevas siempre se revisan.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pqrs_mensajes m JOIN archivos a ON a.id = m.adjunto_archivo_id
                    WHERE a.conjunto_id <> m.conjunto_id) THEN
        ALTER TABLE pqrs_mensajes VALIDATE CONSTRAINT pqrs_mensajes_adjunto_conjunto_fk;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM actuaciones_sancion s JOIN archivos a ON a.id = s.adjunto_archivo_id
                    WHERE a.conjunto_id <> s.conjunto_id) THEN
        ALTER TABLE actuaciones_sancion VALIDATE CONSTRAINT actuaciones_adjunto_conjunto_fk;
    END IF;
END;
$$;

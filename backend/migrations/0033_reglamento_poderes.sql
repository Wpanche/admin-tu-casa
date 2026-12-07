-- Sección «Reglamento» de la configuración y retención de los poderes escaneados (Fase 15).
--
-- 1. configuracion_reglamento: una fila por conjunto con los valores del reglamento de
--    propiedad horizontal que usan las asambleas. Los conjuntos existentes toman los valores
--    por defecto y los nuevos los reciben con un disparador (como configuracion_zonas en 0026).
-- 2. Poderes escaneados: pasados los años de retención que guardó la asamblea desde su fecha,
--    una tarea periódica borra la copia escaneada (S3 y fila de ``archivos``) y el
--    documento del apoderado. Se conservan el poder (unidad, apoderado por nombre, fechas), la
--    asistencia por poder y los votos: la constancia de que la unidad votó por poder.
-- 3. Cada asamblea guarda, al convocarse, la tolerancia del quórum y los años de retención
--    vigentes en el reglamento (la segunda convocatoria los copia de la primera): un cambio
--    posterior del reglamento solo aplica a las asambleas que se convoquen después.
-- 4. Cuándo se adjuntó el acta: desde ahí corren los dos meses del plazo de impugnación
--    (Ley 675, art. 49), vencidos los cuales la copia escaneada solo la descarga el ADMIN.

-- 1. Reglamento ------------------------------------------------------------------------

CREATE TABLE configuracion_reglamento (
    conjunto_id               uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Minutos de espera después de la hora convocada antes de declarar la asamblea sin
    -- quórum (la Ley 675 no la fija; la fija el reglamento).
    minutos_tolerancia_quorum integer NOT NULL DEFAULT 0
                              CHECK (minutos_tolerancia_quorum BETWEEN 0 AND 120),
    -- Sistema de votación y límite de poderes con que arranca cada convocatoria; la
    -- administración los ajusta en cada asamblea.
    sistema_votacion          text NOT NULL DEFAULT 'COEFICIENTE'
                              CHECK (sistema_votacion IN ('COEFICIENTE', 'UNIDAD')),
    -- NULL: sin límite de poderes por apoderado.
    max_poderes               integer CHECK (max_poderes IS NULL OR max_poderes BETWEEN 1 AND 100),
    -- Años que se conservan las copias escaneadas de los poderes, contados desde la fecha de
    -- la asamblea. Las dos reglas anteriores se copian a cada asamblea al convocarla.
    anios_retencion_poderes   integer NOT NULL DEFAULT 10
                              CHECK (anios_retencion_poderes BETWEEN 1 AND 20)
);
INSERT INTO configuracion_reglamento (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_reglamento() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_reglamento (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_reglamento
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_reglamento();

-- 2. Retención de los poderes escaneados ----------------------------------------------

-- Cuándo se depuraron los poderes de la asamblea (la tarea no la vuelve a tomar).
ALTER TABLE asambleas
    ADD COLUMN poderes_depurados_en timestamptz,
    ADD CONSTRAINT asambleas_depuracion_terminada
        CHECK (poderes_depurados_en IS NULL OR cerrada_en IS NOT NULL);
CREATE INDEX asambleas_por_depurar_idx ON asambleas (fecha_hora)
    WHERE poderes_depurados_en IS NULL AND cerrada_en IS NOT NULL;

-- Un poder depurado ya no tiene copia escaneada ni documento del apoderado. El poder en
-- papel sigue reconociéndose porque no lo otorgó nadie desde la app (``otorgado_por_id``).
ALTER TABLE poderes_asamblea
    ADD COLUMN depurado_en timestamptz,
    ALTER COLUMN apoderado_documento DROP NOT NULL,
    DROP CONSTRAINT poderes_asamblea_check,
    ADD CONSTRAINT poderes_asamblea_origen
        CHECK (otorgado_por_id IS NOT NULL OR documento_archivo_id IS NOT NULL
               OR depurado_en IS NOT NULL),
    ADD CONSTRAINT poderes_asamblea_documento_depurado
        CHECK ((apoderado_documento IS NULL) = (depurado_en IS NOT NULL)),
    ADD CONSTRAINT poderes_asamblea_sin_copia_depurado
        CHECK (depurado_en IS NULL OR documento_archivo_id IS NULL);

-- 3. Reglamento de cada asamblea -------------------------------------------------------

ALTER TABLE asambleas
    ADD COLUMN minutos_tolerancia_quorum integer
               CHECK (minutos_tolerancia_quorum BETWEEN 0 AND 120),
    ADD COLUMN anios_retencion_poderes   integer
               CHECK (anios_retencion_poderes BETWEEN 1 AND 20);
-- Las asambleas existentes toman el reglamento vigente de su conjunto.
UPDATE asambleas a
   SET minutos_tolerancia_quorum = r.minutos_tolerancia_quorum,
       anios_retencion_poderes = r.anios_retencion_poderes
  FROM configuracion_reglamento r
 WHERE r.conjunto_id = a.conjunto_id;
ALTER TABLE asambleas
    ALTER COLUMN minutos_tolerancia_quorum SET NOT NULL,
    ALTER COLUMN anios_retencion_poderes SET NOT NULL;

-- 4. Fecha del acta ----------------------------------------------------------------------

ALTER TABLE asambleas ADD COLUMN acta_adjuntada_en timestamptz;
-- Las actas ya adjuntas toman la fecha en que se subió su archivo.
UPDATE asambleas a
   SET acta_adjuntada_en = ar.subido_en
  FROM archivos ar
 WHERE ar.id = a.acta_archivo_id;
ALTER TABLE asambleas
    ADD CONSTRAINT asambleas_acta_con_fecha
        CHECK ((acta_archivo_id IS NULL) = (acta_adjuntada_en IS NULL));

-- El acta adjunta no se reemplaza ni se quita, y su fecha tampoco cambia.
CREATE OR REPLACE FUNCTION acta_asamblea_inmutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.acta_archivo_id IS NOT NULL
       AND (NEW.acta_archivo_id IS DISTINCT FROM OLD.acta_archivo_id
            OR NEW.acta_adjuntada_en IS DISTINCT FROM OLD.acta_adjuntada_en) THEN
        RAISE EXCEPTION 'El acta de la asamblea % ya está adjunta: no se reemplaza', OLD.id;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER asambleas_acta_inmutable ON asambleas;
CREATE TRIGGER asambleas_acta_inmutable
    BEFORE UPDATE OF acta_archivo_id, acta_adjuntada_en ON asambleas
    FOR EACH ROW EXECUTE FUNCTION acta_asamblea_inmutable();

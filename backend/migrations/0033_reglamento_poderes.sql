-- Sección «Reglamento» de la configuración y retención de los poderes escaneados (Fase 15).
--
-- 1. configuracion_reglamento: una fila por conjunto con los valores del reglamento de
--    propiedad horizontal que usan las asambleas. Los conjuntos existentes toman los valores
--    por defecto y los nuevos los reciben con un disparador (como configuracion_zonas en 0026).
-- 2. Poderes escaneados: pasados los años de retención del reglamento desde la fecha de la
--    asamblea, una tarea periódica borra la copia escaneada (S3 y fila de ``archivos``) y el
--    documento del apoderado. Se conservan el poder (unidad, apoderado por nombre, fechas), la
--    asistencia por poder y los votos: la constancia de que la unidad votó por poder.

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
    -- la asamblea.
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

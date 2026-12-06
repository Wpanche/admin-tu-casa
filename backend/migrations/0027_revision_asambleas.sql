-- Revisión del módulo de asambleas (Fase 15).
--
-- 1. Asistencia: origen (APP o MESA), documento de quien llega al salón, quién cerró la
--    asistencia (el asistente, la mesa o el cierre de la asamblea) y el motivo cuando la mesa
--    retira una asistencia hecha desde la app.
-- 2. Votaciones: total de la copropiedad al abrir y al cerrar, y la marca «sin quórum al
--    cierre». Los resultados de las votaciones cerradas se calculan solo con lo guardado.
-- 3. Documentos de apoderado normalizados a letras y números (como la vigilancia antifraude).
-- 4. Inmutabilidad: votos (solo inserción), votaciones cerradas, asistencias cerradas y el
--    acta adjunta.
--
-- Datos existentes (se documenta en el README):
-- - El origen de las asistencias anteriores se deduce: MESA si quien la registró no es el
--   usuario que asiste; APP en otro caso.
-- - El cierre de las asistencias anteriores se deduce: CIERRE si se cerró a la misma hora que
--   la asamblea; MESA si la registró la mesa; ASISTENTE en otro caso. Un retiro que la mesa
--   hizo de una asistencia de la app no se puede distinguir y queda como ASISTENTE.
-- - Las votaciones ya abiertas o cerradas se rellenan con el total ACTUAL de unidades activas
--   y coeficientes del conjunto (no hay forma de saber el de entonces). No se recalcula la
--   marca «sin quórum al cierre» de las votaciones ya cerradas: queda en falso.

-- 1. Asistencia --------------------------------------------------------------------------

ALTER TABLE asistencias_asamblea
    ADD COLUMN origen              text CHECK (origen IN ('APP', 'MESA')),
    ADD COLUMN asistente_documento text
        CHECK (asistente_documento IS NULL OR asistente_documento ~ '^[0-9A-Z]{3,20}$'),
    ADD COLUMN retirada_por        text CHECK (retirada_por IN ('ASISTENTE', 'MESA', 'CIERRE')),
    ADD COLUMN motivo_retiro       text
        CHECK (motivo_retiro IS NULL OR length(btrim(motivo_retiro)) BETWEEN 1 AND 1000);

UPDATE asistencias_asamblea
   SET origen = CASE WHEN usuario_id IS DISTINCT FROM registrada_por_id THEN 'MESA' ELSE 'APP' END;

UPDATE asistencias_asamblea s
   SET retirada_por = CASE
           WHEN a.cerrada_en IS NOT NULL AND s.retiro_en = a.cerrada_en THEN 'CIERRE'
           WHEN s.origen = 'MESA' THEN 'MESA'
           ELSE 'ASISTENTE'
       END
  FROM asambleas a
 WHERE a.id = s.asamblea_id AND s.retiro_en IS NOT NULL;

ALTER TABLE asistencias_asamblea
    ALTER COLUMN origen SET NOT NULL,
    ADD CONSTRAINT asistencias_retiro_coherente
        CHECK ((retiro_en IS NULL) = (retirada_por IS NULL)),
    ADD CONSTRAINT asistencias_documento_de_mesa
        CHECK (origen = 'MESA' OR asistente_documento IS NULL),
    -- El motivo solo acompaña un retiro hecho por la mesa.
    ADD CONSTRAINT asistencias_motivo_de_mesa
        CHECK (motivo_retiro IS NULL OR retirada_por = 'MESA');

-- 2. Votaciones --------------------------------------------------------------------------

ALTER TABLE votaciones_asamblea
    ADD COLUMN unidades_total_apertura    integer,
    ADD COLUMN coeficiente_total_apertura numeric(9, 4),
    ADD COLUMN unidades_total_cierre      integer,
    ADD COLUMN coeficiente_total_cierre   numeric(9, 4),
    ADD COLUMN sin_quorum_al_cierre       boolean NOT NULL DEFAULT false;

UPDATE votaciones_asamblea v
   SET unidades_total_apertura = t.unidades,
       coeficiente_total_apertura = t.coeficiente
  FROM (SELECT c.id AS conjunto_id,
               (SELECT count(*) FROM unidades u WHERE u.conjunto_id = c.id AND u.activa)
                   AS unidades,
               (SELECT coalesce(sum(u.coeficiente), 0) FROM unidades u
                 WHERE u.conjunto_id = c.id AND u.activa) AS coeficiente
          FROM conjuntos c) t
 WHERE t.conjunto_id = v.conjunto_id AND v.abierta_en IS NOT NULL;

UPDATE votaciones_asamblea
   SET unidades_total_cierre = unidades_total_apertura,
       coeficiente_total_cierre = coeficiente_total_apertura
 WHERE cerrada_en IS NOT NULL;

ALTER TABLE votaciones_asamblea
    ADD CONSTRAINT votaciones_total_apertura
        CHECK ((abierta_en IS NULL)
               = (unidades_total_apertura IS NULL AND coeficiente_total_apertura IS NULL)),
    ADD CONSTRAINT votaciones_total_cierre
        CHECK ((cerrada_en IS NULL)
               = (unidades_total_cierre IS NULL AND coeficiente_total_cierre IS NULL)),
    ADD CONSTRAINT votaciones_sin_quorum_cerrada
        CHECK (NOT sin_quorum_al_cierre OR estado = 'CERRADA');

-- 3. Documentos de apoderado -------------------------------------------------------------

UPDATE poderes_asamblea
   SET apoderado_documento = upper(regexp_replace(apoderado_documento, '[^0-9A-Za-z]', '', 'g'))
 WHERE apoderado_documento ~ '[^0-9A-Z]'
   AND length(regexp_replace(apoderado_documento, '[^0-9A-Za-z]', '', 'g')) >= 3;

-- 4. Inmutabilidad -----------------------------------------------------------------------

CREATE FUNCTION votos_asamblea_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'votos_asamblea es de solo inserción: el voto no se cambia ni se borra';
END;
$$;
CREATE TRIGGER votos_asamblea_solo_insercion
    BEFORE UPDATE OR DELETE ON votos_asamblea
    FOR EACH ROW EXECUTE FUNCTION votos_asamblea_inmutables();

CREATE FUNCTION votacion_cerrada_inmutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.estado = 'CERRADA' THEN
        RAISE EXCEPTION 'La votación % ya se cerró: no se modifica ni se borra', OLD.id;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER votaciones_cerradas_inmutables
    BEFORE UPDATE OR DELETE ON votaciones_asamblea
    FOR EACH ROW EXECUTE FUNCTION votacion_cerrada_inmutable();

-- Una asistencia cerrada (con retiro) es historia del quórum. El cierre de la asamblea solo
-- toca las abiertas (``retiro_en IS NULL``), así que sigue funcionando.
CREATE FUNCTION asistencia_cerrada_inmutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.retiro_en IS NOT NULL THEN
        RAISE EXCEPTION 'La asistencia % ya se cerró: no se modifica ni se borra', OLD.id;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER asistencias_cerradas_inmutables
    BEFORE UPDATE OR DELETE ON asistencias_asamblea
    FOR EACH ROW EXECUTE FUNCTION asistencia_cerrada_inmutable();

-- El acta adjunta no se reemplaza ni se quita.
CREATE FUNCTION acta_asamblea_inmutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.acta_archivo_id IS NOT NULL
       AND NEW.acta_archivo_id IS DISTINCT FROM OLD.acta_archivo_id THEN
        RAISE EXCEPTION 'El acta de la asamblea % ya está adjunta: no se reemplaza', OLD.id;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER asambleas_acta_inmutable
    BEFORE UPDATE OF acta_archivo_id ON asambleas
    FOR EACH ROW EXECUTE FUNCTION acta_asamblea_inmutable();

-- Elección del consejo de administración en la asamblea (Ley 675 de 2001, arts. 53 a 55).
--
-- 1. La administración marca que una asamblea elige consejo. Desde ahí, y hasta que se
--    prepare la elección, los propietarios se postulan (o la mesa postula a quien se postule
--    en el salón) y cada postulante puede retirarse.
-- 2. La elección es una votación de la asamblea de tipo ELECCION_CONSEJO: cada opción es un
--    postulante (``candidatos`` va en el mismo orden que ``opciones``) y cada unidad marca
--    hasta ``puestos`` postulantes. Un voto por opción marcada, con el peso de la unidad:
--    quedan elegidos los ``puestos`` con más peso. Usa el quórum, la asistencia y la mesa de
--    las demás votaciones.
-- 3. El cambio de consejo que registra la administración puede citar la elección de la que
--    salió, para que el consejo saliente o tuCasa vean el resultado al aprobarlo.

-- 1. Postulaciones ------------------------------------------------------------------------

ALTER TABLE asambleas ADD COLUMN elige_consejo boolean NOT NULL DEFAULT false;

CREATE TABLE postulaciones_consejo (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id        uuid NOT NULL,
    asamblea_id        uuid NOT NULL,
    usuario_id         uuid NOT NULL REFERENCES usuarios (id),
    presentacion       text CHECK (presentacion IS NULL
                                   OR length(btrim(presentacion)) BETWEEN 1 AND 500),
    postulada_en       timestamptz NOT NULL,
    registrada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    retirada_en        timestamptz,
    FOREIGN KEY (asamblea_id, conjunto_id) REFERENCES asambleas (id, conjunto_id)
);
-- Una postulación vigente por persona y asamblea.
CREATE UNIQUE INDEX postulaciones_vigente_idx ON postulaciones_consejo (asamblea_id, usuario_id)
    WHERE retirada_en IS NULL;

-- 2. Elección en la votación --------------------------------------------------------------

ALTER TABLE votaciones_asamblea
    ADD COLUMN tipo       text NOT NULL DEFAULT 'DECISION'
                          CHECK (tipo IN ('DECISION', 'ELECCION_CONSEJO')),
    ADD COLUMN puestos    integer CHECK (puestos IS NULL OR puestos BETWEEN 1 AND 15),
    ADD COLUMN candidatos uuid[],
    DROP CONSTRAINT votaciones_asamblea_opciones_check,
    ADD CONSTRAINT votaciones_asamblea_opciones_check
        CHECK (cardinality(opciones) BETWEEN 2 AND 10
               OR (tipo = 'ELECCION_CONSEJO' AND cardinality(opciones) BETWEEN 1 AND 40)),
    ADD CONSTRAINT votaciones_eleccion_coherente
        CHECK ((tipo = 'ELECCION_CONSEJO')
               = (puestos IS NOT NULL AND candidatos IS NOT NULL)),
    ADD CONSTRAINT votaciones_eleccion_candidatos
        CHECK (candidatos IS NULL
               OR (cardinality(candidatos) = cardinality(opciones)
                   AND puestos <= cardinality(candidatos)));
-- Una sola elección de consejo por asamblea.
CREATE UNIQUE INDEX votaciones_una_eleccion_idx ON votaciones_asamblea (asamblea_id)
    WHERE tipo = 'ELECCION_CONSEJO';

-- En una elección la unidad deja un voto por cada postulante que marca: el voto único por
-- unidad pasa a ser único por unidad y opción (la aplicación exige una sola opción en las
-- votaciones de decisión).
ALTER TABLE votos_asamblea
    DROP CONSTRAINT votos_asamblea_votacion_id_unidad_id_key,
    ADD CONSTRAINT votos_asamblea_unidad_opcion_key UNIQUE (votacion_id, unidad_id, opcion);

-- 3. Cambio de consejo que sale de una elección -------------------------------------------

ALTER TABLE votaciones_asamblea ADD CONSTRAINT votaciones_id_conjunto_key UNIQUE (id, conjunto_id);
ALTER TABLE cambios_consejo
    ADD COLUMN eleccion_id uuid,
    ADD CONSTRAINT cambios_consejo_eleccion_fkey
        FOREIGN KEY (eleccion_id, conjunto_id) REFERENCES votaciones_asamblea (id, conjunto_id);

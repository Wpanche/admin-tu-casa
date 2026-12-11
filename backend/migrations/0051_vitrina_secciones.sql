-- Más secciones en la página pública del conjunto: horario de atención de la administración,
-- cómo es el sector y los documentos que la administración decide publicar (reglamento de
-- propiedad horizontal y manual de convivencia).

ALTER TABLE vitrinas
    -- Una línea por franja, p. ej. «Lunes a viernes: 8:00 a. m. a 5:00 p. m.».
    ADD COLUMN horario_atencion text[] NOT NULL DEFAULT '{}'
        CHECK (cardinality(horario_atencion) <= 7),
    -- Transporte, comercio y lugares cercanos.
    ADD COLUMN sector text NOT NULL DEFAULT '' CHECK (length(sector) <= 1500),
    -- Documentos del conjunto que se pueden descargar sin sesión. Al leerlos se filtran los que
    -- ya no están activos o no son de una categoría publicable.
    ADD COLUMN documentos_publicos uuid[] NOT NULL DEFAULT '{}'
        CHECK (cardinality(documentos_publicos) <= 10);

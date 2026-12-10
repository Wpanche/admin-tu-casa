-- Logo del conjunto: encabeza los documentos PDF, la página pública y el portal.
-- Una fila por conjunto; al reemplazarlo, el archivo anterior se borra.
CREATE TABLE logos_conjunto (
    conjunto_id        uuid PRIMARY KEY REFERENCES conjuntos (id),
    archivo_id         uuid NOT NULL,
    actualizado_por_id uuid NOT NULL REFERENCES usuarios (id),
    actualizado_en     timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);

-- Imagen de portada (banner) de la página pública del conjunto: va de fondo en el encabezado.
-- Es un archivo del conjunto (JPG o PNG sin metadatos); NULL deja el fondo de color.

ALTER TABLE vitrinas
    ADD COLUMN banner_archivo_id uuid,
    ADD FOREIGN KEY (banner_archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id);

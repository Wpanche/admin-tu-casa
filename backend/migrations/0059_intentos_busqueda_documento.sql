-- Límite de búsquedas por documento en portería (hallazgo H6 del QA del guarda).
--
-- La búsqueda de visitas por documento es otro camino para consultar visitantes: igual que los
-- códigos cortos inexistentes, cada búsqueda sin resultado queda como intento fallido del guarda
-- y se limita en una ventana de un minuto. Cada tipo de búsqueda lleva su propia cuenta.
ALTER TABLE intentos_codigo
    ADD COLUMN tipo text NOT NULL DEFAULT 'CODIGO' CHECK (tipo IN ('CODIGO', 'DOCUMENTO'));

DROP INDEX intentos_codigo_guarda_idx;
CREATE INDEX intentos_codigo_guarda_idx ON intentos_codigo (guarda_id, tipo, creado_en DESC);

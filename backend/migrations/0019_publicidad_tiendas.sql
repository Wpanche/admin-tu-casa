-- Fase 20: el conjunto decide si muestra la publicidad de tiendas cercanas (README, 6.26).
-- Encendida por defecto, como hasta ahora; apagarla pasa por la aprobación del consejo. Apagada,
-- ninguna tienda aparece en el conjunto ni suma impresiones o clics.

ALTER TABLE configuracion_comercio
    ADD COLUMN tiendas_habilitadas boolean NOT NULL DEFAULT true;

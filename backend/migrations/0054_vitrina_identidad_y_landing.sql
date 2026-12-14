-- Más contenido para la página pública del conjunto, el color del conjunto en el portal y los
-- datos comerciales de la página de venta de tuCasa. Todo es opcional: lo existente no cambia.
--
-- 1. vitrinas: lema bajo el nombre, foto elegida como portada del encabezado, WhatsApp de
--    contacto, año de construcción, si se publica el total de viviendas y si el portal interno
--    usa el color de la página.
-- 2. presencia_comercial_plataforma: WhatsApp, enlace para agendar una demostración y si la
--    página de venta muestra las cifras reales de la plataforma. Una sola fila; la edita el
--    SUPER_ADMIN.

-- 1. Vitrina del conjunto -------------------------------------------------------------------

-- La portada referencia la foto junto con su conjunto: no puede apuntar a la foto de otro.
ALTER TABLE vitrina_fotos ADD UNIQUE (id, conjunto_id);

ALTER TABLE vitrinas
    ADD COLUMN lema text CHECK (length(btrim(lema)) BETWEEN 1 AND 140),
    ADD COLUMN foto_portada_id uuid,
    -- Solo dígitos con el indicativo del país (el formato de los enlaces de WhatsApp).
    ADD COLUMN whatsapp_contacto text CHECK (whatsapp_contacto ~ '^[0-9]{8,15}$'),
    ADD COLUMN anio_construccion integer CHECK (anio_construccion BETWEEN 1900 AND 2100),
    ADD COLUMN mostrar_total_unidades boolean NOT NULL DEFAULT false,
    ADD COLUMN usar_color_en_portal boolean NOT NULL DEFAULT false,
    -- Si se borra la foto, la página vuelve a usar la primera (sin tocar conjunto_id).
    ADD FOREIGN KEY (foto_portada_id, conjunto_id) REFERENCES vitrina_fotos (id, conjunto_id)
        ON DELETE SET NULL (foto_portada_id);

-- 2. Página de venta ------------------------------------------------------------------------

CREATE TABLE presencia_comercial_plataforma (
    unica                   boolean PRIMARY KEY DEFAULT true CHECK (unica),
    whatsapp                text CHECK (whatsapp ~ '^[0-9]{8,15}$'),
    url_demo                text CHECK (url_demo ~ '^https://[^\s]+$' AND length(url_demo) <= 500),
    -- Sin esta marca la página de venta nunca muestra cuántos conjuntos y viviendas atiende.
    mostrar_cifras_publicas boolean NOT NULL DEFAULT false,
    actualizado_por_id      uuid NOT NULL REFERENCES usuarios (id),
    actualizado_en          timestamptz NOT NULL
);

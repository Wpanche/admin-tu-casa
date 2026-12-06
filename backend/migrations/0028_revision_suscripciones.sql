-- Revisión del módulo de suscripciones y plataforma (Fase 8).
--
-- 1. Foto del emisor en cada factura de suscripción: el PDF (y su regeneración) usa los datos
--    de tuCasa vigentes al emitir, no los actuales.
-- 2. Pagos de suscripción idempotentes: la referencia de una transferencia o consignación no
--    se repite para el mismo método.
-- 3. NIT del conjunto único por su forma normalizada (sin dígito de verificación ni ceros a
--    la izquierda), como los proveedores en la 0020.
-- 4. Un conjunto con la suscripción cancelada queda inactivo: las tareas periódicas lo saltan.
--
-- Datos existentes (se documenta en el README):
-- - Las facturas ya emitidas toman como foto los datos de facturación ACTUALES de tuCasa (no
--   hay forma de saber los de entonces).
-- - Si ya hubiera referencias de pago o NIT repetidos, el índice correspondiente no se crea
--   (la aplicación igual valida los nuevos) y se avisa para depurarlos a mano.
-- - Los conjuntos con la suscripción ya cancelada pasan a inactivos.

-- 1. Foto del emisor ------------------------------------------------------------------------

ALTER TABLE facturas_suscripcion ADD COLUMN emisor jsonb;

UPDATE facturas_suscripcion f
   SET emisor = jsonb_build_object(
           'razon_social', d.razon_social,
           'nit', d.nit,
           'direccion', d.direccion,
           'ciudad', d.ciudad,
           'telefono', d.telefono,
           'email', d.email::text,
           'instrucciones_pago', d.instrucciones_pago)
  FROM datos_facturacion_plataforma d
 WHERE f.emisor IS NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM facturas_suscripcion WHERE emisor IS NULL) THEN
        RAISE WARNING 'Hay facturas de suscripción sin datos del emisor: emisor queda opcional';
    ELSE
        ALTER TABLE facturas_suscripcion ALTER COLUMN emisor SET NOT NULL;
    END IF;
END
$$;

-- 2. Pagos idempotentes ---------------------------------------------------------------------

-- Los pagos de suscripción no se anulan (solo inserción), así que la referencia es única entre
-- todos los pagos del mismo método.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM pagos_suscripcion
         GROUP BY metodo, upper(btrim(referencia))
        HAVING count(*) > 1
    ) THEN
        RAISE WARNING 'Hay referencias de pago de suscripción repetidas: no se creó el índice único';
    ELSE
        CREATE UNIQUE INDEX pagos_suscripcion_referencia_idx
            ON pagos_suscripcion (metodo, upper(btrim(referencia)));
    END IF;
END
$$;

-- 3. NIT normalizado del conjunto -------------------------------------------------------------

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM conjuntos
         GROUP BY ltrim(split_part(nit, '-', 1), '0')
        HAVING count(*) > 1
    ) THEN
        RAISE WARNING 'Hay conjuntos con el mismo NIT normalizado: no se creó el índice único';
    ELSE
        CREATE UNIQUE INDEX conjuntos_nit_normalizado_idx
            ON conjuntos ((ltrim(split_part(nit, '-', 1), '0')));
    END IF;
END
$$;

-- 4. Conjuntos con la suscripción cancelada ---------------------------------------------------

UPDATE conjuntos c
   SET activo = false
  FROM suscripciones s
 WHERE s.conjunto_id = c.id AND s.estado = 'CANCELADA' AND c.activo;

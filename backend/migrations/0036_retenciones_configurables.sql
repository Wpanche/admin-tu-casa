-- Plazos de retención configurables. Hasta ahora eran constantes fijas en el código; pasan a la
-- base con los mismos valores por defecto, y las tareas periódicas leen el valor vigente en cada
-- corrida.
--
-- 1. configuracion_retencion: sección «Retención de datos» de la configuración del conjunto
--    (la propone la administración y la aprueba el consejo, como las demás secciones). Una fila
--    por conjunto; los existentes toman el valor por defecto y los nuevos lo reciben con un
--    disparador (como configuracion_reglamento).
-- 2. retencion_plataforma: plazos que fija tuCasa para todos los conjuntos (una sola fila). Los
--    edita el SUPER_ADMIN y cada cambio queda en audit_log con el antes y el después.

-- 1. Por conjunto ------------------------------------------------------------------------

CREATE TABLE configuracion_retencion (
    conjunto_id                  uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Días que un emprendimiento rechazado o retirado conserva sus canales de contacto y sus
    -- fotos (tarea emprendimientosAnonimizados). Se conservan el nombre, la categoría, el
    -- estado y el motivo.
    dias_emprendimientos_cerrados integer NOT NULL DEFAULT 90
                                 CHECK (dias_emprendimientos_cerrados BETWEEN 1 AND 3650)
);
INSERT INTO configuracion_retencion (conjunto_id) SELECT id FROM conjuntos;

CREATE FUNCTION crear_configuracion_retencion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO configuracion_retencion (conjunto_id) VALUES (NEW.id);
    RETURN NEW;
END;
$$;
CREATE TRIGGER conjuntos_configuracion_retencion
    AFTER INSERT ON conjuntos
    FOR EACH ROW EXECUTE FUNCTION crear_configuracion_retencion();

-- 2. Plataforma --------------------------------------------------------------------------

CREATE TABLE retencion_plataforma (
    unica                   boolean PRIMARY KEY DEFAULT true CHECK (unica),
    -- Días que se conservan los eventos cerrados con las apps de domicilios y las marcas de
    -- pedidos cancelados (tarea eventosDomiciliosPurgados).
    dias_eventos_domicilios integer NOT NULL DEFAULT 90
                            CHECK (dias_eventos_domicilios BETWEEN 1 AND 3650),
    -- Días tras los que se vacían el asunto y el cuerpo de los correos ya despachados (tarea
    -- correosDepurados); se conservan el estado, el destinatario, el tipo y las fechas.
    dias_cuerpo_correos     integer NOT NULL DEFAULT 90
                            CHECK (dias_cuerpo_correos BETWEEN 1 AND 3650),
    -- Días tras los que se borran los avisos push cerrados (tarea avisosPushPurgados).
    dias_avisos_push        integer NOT NULL DEFAULT 30
                            CHECK (dias_avisos_push BETWEEN 1 AND 3650),
    -- NULL mientras rijan los valores por defecto de esta migración.
    actualizado_por_id      uuid REFERENCES usuarios (id),
    actualizado_en          timestamptz,
    CHECK ((actualizado_por_id IS NULL) = (actualizado_en IS NULL))
);
INSERT INTO retencion_plataforma DEFAULT VALUES;

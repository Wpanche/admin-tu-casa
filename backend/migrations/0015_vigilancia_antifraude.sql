-- Fase 16: vigilancia antifraude con IA (README, 6.17). Complemento que tuCasa ofrece aparte:
-- queda construido, apagado y oculto en cada conjunto hasta que el SUPER_ADMIN lo enciende.

-- Parámetros nuevos del motor (valores iniciales que el SUPER_ADMIN ajusta por conjunto).
ALTER TABLE habilitaciones_ia
    -- Porcentaje sobre el contrato, el mismo servicio en otros meses o el presupuesto que se
    -- considera sobrecosto.
    ADD COLUMN pct_sobrecosto integer NOT NULL DEFAULT 60 CHECK (pct_sobrecosto BETWEEN 1 AND 300),
    -- Cotizaciones mínimas de un contrato que supera el umbral de unanimidad del consejo.
    ADD COLUMN min_cotizaciones integer NOT NULL DEFAULT 2
        CHECK (min_cotizaciones BETWEEN 1 AND 10);

-- Bitácora del complemento por conjunto: activaciones, cambios, apagados y pausas por tope.
-- Solo admite inserciones.
CREATE TABLE bitacora_vigilancia_ia (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id        uuid NOT NULL REFERENCES conjuntos (id),
    accion             text NOT NULL CHECK (accion IN (
                           'ACTIVADA', 'ACTUALIZADA', 'APAGADA', 'PAUSADA_POR_TOPE')),
    motivo             text CHECK (motivo IS NULL OR length(btrim(motivo)) BETWEEN 3 AND 500),
    limite_mensual_usd numeric(10, 2) CHECK (limite_mensual_usd > 0),
    frecuencia         text CHECK (frecuencia IN ('SEMANAL', 'MENSUAL')),
    -- Mes (AAAA-MM) de la pausa por tope; una sola pausa por mes.
    mes                text CHECK (mes ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    costo_mes_usd      numeric(12, 6) CHECK (costo_mes_usd >= 0),
    -- Nulo cuando lo registra el sistema (pausa por tope).
    registrada_por_id  uuid REFERENCES usuarios (id),
    registrada_en      timestamptz NOT NULL,
    CHECK ((accion = 'PAUSADA_POR_TOPE') = (mes IS NOT NULL)),
    CHECK ((accion = 'PAUSADA_POR_TOPE') = (registrada_por_id IS NULL)),
    CHECK (accion = 'PAUSADA_POR_TOPE' OR motivo IS NOT NULL),
    CHECK ((accion IN ('ACTIVADA', 'ACTUALIZADA')) = (limite_mensual_usd IS NOT NULL)),
    CHECK ((accion IN ('ACTIVADA', 'ACTUALIZADA')) = (frecuencia IS NOT NULL))
);
CREATE INDEX bitacora_vigilancia_conjunto_idx
    ON bitacora_vigilancia_ia (conjunto_id, registrada_en DESC);
CREATE UNIQUE INDEX bitacora_vigilancia_pausa_idx
    ON bitacora_vigilancia_ia (conjunto_id, mes) WHERE accion = 'PAUSADA_POR_TOPE';

CREATE FUNCTION bitacora_vigilancia_solo_insercion() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'bitacora_vigilancia_ia es de solo inserción';
END;
$$;
CREATE TRIGGER bitacora_vigilancia_inmutable
    BEFORE UPDATE OR DELETE ON bitacora_vigilancia_ia
    FOR EACH ROW EXECUTE FUNCTION bitacora_vigilancia_solo_insercion();

-- Las habilitaciones anteriores a esta fase quedan en la bitácora como su activación.
INSERT INTO bitacora_vigilancia_ia (
    conjunto_id, accion, motivo, limite_mensual_usd, frecuencia, registrada_por_id, registrada_en)
SELECT conjunto_id, 'ACTIVADA', motivo, limite_mensual_usd, frecuencia, habilitada_por_id,
       habilitada_en
  FROM habilitaciones_ia;
INSERT INTO bitacora_vigilancia_ia (
    conjunto_id, accion, motivo, registrada_por_id, registrada_en)
SELECT conjunto_id, 'APAGADA', motivo_deshabilitacion, deshabilitada_por_id, deshabilitada_en
  FROM habilitaciones_ia
 WHERE NOT habilitada;

-- Ninguna señal se borra, y una señal cerrada (descartada con respuesta o convertida en
-- hallazgo) ya no cambia.
CREATE FUNCTION senales_riesgo_sin_borrado() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'las señales de riesgo no se borran';
    END IF;
    IF OLD.estado IN ('DESCARTADA', 'CONVERTIDA_EN_HALLAZGO') THEN
        RAISE EXCEPTION 'una señal cerrada no cambia';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER senales_riesgo_inmutables
    BEFORE UPDATE OR DELETE ON senales_riesgo
    FOR EACH ROW EXECUTE FUNCTION senales_riesgo_sin_borrado();

-- Cotizaciones que respaldan un contrato (nulo: no se registraron).
ALTER TABLE contratos_proveedor
    ADD COLUMN cotizaciones integer CHECK (cotizaciones BETWEEN 0 AND 20);

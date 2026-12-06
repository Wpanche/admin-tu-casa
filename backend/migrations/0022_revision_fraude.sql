-- Revisión del módulo de vigilancia antifraude con IA (README, 6.17).
--
-- 1. El gasto de la IA se guarda después de cada llamada, en su propia transacción, junto con
--    los egresos que ya leyó y las señales que encontró. Si el worker se cae, el tope mensual
--    ve lo gastado y el reintento no vuelve a pagar por los mismos soportes. ``latido_en`` es
--    la última señal de vida del worker que la procesa: una revisión EN_PROCESO se considera
--    abandonada cuando el latido es viejo, no cuando empezó hace mucho.
-- 2. Al apagar el módulo, las revisiones pendientes quedan CANCELADA (sin aviso de falla).
-- 3. Una revisión FALLIDA o que se detuvo por el tope ya no ocupa el periodo: el calendario la
--    vuelve a encolar (con un número acotado de reintentos) y así se leen los soportes que
--    quedaron pendientes.
ALTER TABLE revisiones_ia
    ADD COLUMN latido_en timestamptz,
    ADD COLUMN egresos_leidos uuid[] NOT NULL DEFAULT '{}',
    -- Señales de la IA de llamadas ya pagadas que aún no se guardaron como señales de riesgo.
    ADD COLUMN senales_ia jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(senales_ia) = 'array'),
    -- Casos con señales de reglas o estadística en los que la IA no encontró nada (para que el
    -- SUPER_ADMIN vea si el modelo pudo haber sido manipulado por el contenido de un soporte).
    ADD COLUMN casos_ia_sin_senal integer NOT NULL DEFAULT 0 CHECK (casos_ia_sin_senal >= 0);

ALTER TABLE revisiones_ia DROP CONSTRAINT revisiones_ia_estado_check;
ALTER TABLE revisiones_ia ADD CONSTRAINT revisiones_ia_estado_check CHECK (estado IN (
    'EN_COLA', 'EN_PROCESO', 'COMPLETADA', 'FALLIDA', 'CANCELADA'));
DO $$
DECLARE
    nombre text;
BEGIN
    FOR nombre IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'revisiones_ia'::regclass AND contype = 'c'
           AND pg_get_constraintdef(oid) LIKE '%terminada_en IS NOT NULL%'
    LOOP
        EXECUTE format('ALTER TABLE revisiones_ia DROP CONSTRAINT %I', nombre);
    END LOOP;
END $$;
ALTER TABLE revisiones_ia ADD CONSTRAINT revisiones_ia_terminada_check
    CHECK ((estado IN ('COMPLETADA', 'FALLIDA', 'CANCELADA')) = (terminada_en IS NOT NULL));

-- Una sola revisión vigente del calendario por periodo: las fallidas, las canceladas y las
-- que se detuvieron por el tope no cuentan (el calendario decide cuándo reintentarlas).
DROP INDEX revisiones_ia_periodo_idx;
CREATE UNIQUE INDEX revisiones_ia_periodo_idx
    ON revisiones_ia (conjunto_id, periodo_desde, periodo_hasta)
    WHERE NOT manual AND estado NOT IN ('FALLIDA', 'CANCELADA') AND NOT limite_alcanzado;
CREATE INDEX revisiones_ia_periodos_idx
    ON revisiones_ia (conjunto_id, periodo_desde, periodo_hasta, encolada_en DESC)
    WHERE NOT manual;

-- Personas del conjunto involucradas en la señal (por ejemplo, el consejero cuyo documento
-- coincide con el NIT de un proveedor). No la ven ni la resuelven. Agregar la columna no
-- dispara el disparador de inmutabilidad (solo filas que se actualizan).
ALTER TABLE senales_riesgo ADD COLUMN involucrados uuid[] NOT NULL DEFAULT '{}';

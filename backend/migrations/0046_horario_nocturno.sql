-- Zonas que cierran después de medianoche (un salón social de 6:00 a 3:00 del día siguiente) y
-- reservas que pasan la medianoche (de 22:00 a 2:00). Una hora final menor o igual que la inicial
-- significa que termina al día siguiente; la reserva sigue perteneciendo a la fecha en que empieza.
-- Una zona con la misma hora de apertura y cierre está abierta las 24 horas.

-- Final real de una franja que empieza en `fecha` a la hora `inicio`.
CREATE FUNCTION fin_franja(fecha date, inicio time, fin time) RETURNS timestamp
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    AS $$ SELECT fecha + fin + CASE WHEN fin <= inicio THEN interval '1 day' ELSE interval '0' END $$;

ALTER TABLE zonas_comunes DROP CONSTRAINT zonas_comunes_check;

ALTER TABLE reservas_zona DROP CONSTRAINT reservas_zona_check;
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_horas_check CHECK (hora_fin <> hora_inicio);

-- Dos reservas vivas de la misma zona nunca se cruzan, también entre una noche y la madrugada
-- siguiente.
ALTER TABLE reservas_zona DROP CONSTRAINT reservas_zona_zona_comun_id_tsrange_excl;
ALTER TABLE reservas_zona ADD CONSTRAINT reservas_zona_sin_cruces EXCLUDE USING gist (
    zona_comun_id WITH =,
    tsrange(fecha_reserva + hora_inicio, fin_franja(fecha_reserva, hora_inicio, hora_fin)) WITH &&
) WHERE (estado IN ('PENDIENTE_PAGO', 'CONFIRMADA'));

ALTER TABLE reservas_externas DROP CONSTRAINT reservas_externas_check3;
ALTER TABLE reservas_externas ADD CONSTRAINT reservas_externas_zona_check CHECK (recurso <> 'ZONA' OR (
    zona_comun_id IS NOT NULL AND parqueadero_id IS NULL AND hora_inicio IS NOT NULL
    AND hora_fin <> hora_inicio AND asistentes IS NOT NULL AND dias IS NULL
    AND tipo_vehiculo IS NULL AND placa IS NULL));

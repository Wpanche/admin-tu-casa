-- Revisión del módulo de portería y acceso.

-- Topes de las visitas que registra el residente: duración máxima de la franja y antelación
-- máxima con que puede empezar. Los cambia el conjunto con el motor de configuración.
ALTER TABLE configuracion_porteria
    ADD COLUMN horas_max_duracion_visita integer NOT NULL DEFAULT 168
        CHECK (horas_max_duracion_visita BETWEEN 1 AND 720),
    ADD COLUMN dias_max_antelacion_visita integer NOT NULL DEFAULT 60
        CHECK (dias_max_antelacion_visita BETWEEN 1 AND 365);

-- Correspondencia: el nombre de quien la recibió se anonimiza con la retención de datos de
-- visitantes (Ley 1581). La entrega anonimizada ya no exige ese nombre.
ALTER TABLE correspondencia ADD COLUMN anonimizado_en timestamptz;
ALTER TABLE correspondencia DROP CONSTRAINT correspondencia_check1;
ALTER TABLE correspondencia ADD CONSTRAINT correspondencia_recibido_por_check
    CHECK (estado <> 'ENTREGADO' OR anonimizado_en IS NOT NULL
           OR length(btrim(recibido_por_nombre)) > 0);
CREATE INDEX correspondencia_retencion_idx ON correspondencia (fecha_entrega)
    WHERE anonimizado_en IS NULL AND estado = 'ENTREGADO';

-- Trasteos: al anonimizar también se borran la placa, la empresa, las observaciones de la
-- portería, las novedades y la referencia a la foto. La placa sigue siendo obligatoria mientras
-- el trasteo no se haya anonimizado.
ALTER TABLE trasteos ALTER COLUMN placa_vehiculo DROP NOT NULL;
ALTER TABLE trasteos ADD CONSTRAINT trasteos_placa_requerida
    CHECK (anonimizado_en IS NOT NULL OR placa_vehiculo IS NOT NULL);
-- Franjas de trasteo que se cruzan en el mismo día del conjunto.
CREATE INDEX trasteos_activos_idx ON trasteos (conjunto_id, fecha)
    WHERE estado IN ('SOLICITADO', 'APROBADO', 'EN_CURSO');

-- Llamadas que siguen timbrando: la tarea periódica las da por no contestadas.
CREATE INDEX llamadas_timbrando_idx ON llamadas_porteria (inicio) WHERE estado = 'TIMBRANDO';

-- Correos de portería (visitas y correspondencia) que se purgan con la retención.
CREATE INDEX envios_correo_retencion_idx ON envios_correo (conjunto_id, tipo, creado_en);

-- Fase 19: restricción del uso de zonas comunes no esenciales como sanción de convivencia
-- (Art. 59 num. 3 Ley 675). La conducta dice cuántos días de restricción acarrea; la decisión
-- los copia al proceso y la restricción corre desde el día en que la sanción queda en firme.
-- Una zona esencial nunca se restringe, ni por sanción ni por mora.

ALTER TABLE zonas_comunes
    ADD COLUMN esencial boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT zonas_esencial_sin_bloqueo_por_mora CHECK (NOT (esencial AND bloquear_si_en_mora));

ALTER TABLE conductas_sancionables
    ADD COLUMN dias_restriccion integer NOT NULL DEFAULT 0
        CHECK (dias_restriccion BETWEEN 0 AND 365);

ALTER TABLE procesos_sancion
    ADD COLUMN dias_restriccion integer CHECK (dias_restriccion BETWEEN 0 AND 365),
    -- Días de la restricción (ambos inclusive); solo existen con la sanción en firme.
    ADD COLUMN restriccion_desde date,
    ADD COLUMN restriccion_hasta date,
    ADD CONSTRAINT procesos_restriccion_completa
        CHECK ((restriccion_desde IS NULL) = (restriccion_hasta IS NULL)),
    ADD CONSTRAINT procesos_restriccion_en_firme
        CHECK (restriccion_desde IS NULL
               OR (estado = 'EN_FIRME' AND dias_restriccion > 0
                   AND restriccion_hasta = restriccion_desde + dias_restriccion - 1));

CREATE INDEX procesos_restriccion_idx ON procesos_sancion (conjunto_id, unidad_id, restriccion_hasta)
    WHERE restriccion_hasta IS NOT NULL;

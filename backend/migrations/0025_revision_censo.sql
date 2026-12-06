-- Revisión del módulo de censo y configuración.

-- Vehículos: quién registró cada uno. Al terminar la residencia de esa persona se desactivan los
-- vehículos que registró en la unidad. Las filas anteriores no tienen registrador conocido.
ALTER TABLE vehiculos ADD COLUMN registrado_por_id uuid REFERENCES usuarios (id);
CREATE INDEX vehiculos_registrador_idx ON vehiculos (unidad_id, registrado_por_id) WHERE activo;

-- Solicitudes de cambio: por qué se resolvió una solicitud sin votos de rechazo (por ejemplo,
-- porque al aprobarla ya no se podía aplicar).
ALTER TABLE solicitudes_cambio ADD COLUMN motivo_resolucion text;

-- Una solicitud resuelta (y sus votos) es historia: no se modifica ni se borra. Mientras está
-- pendiente sí cambia (votos, recordatorio y su resolución).
CREATE FUNCTION solicitudes_cambio_resueltas_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'las solicitudes de cambio no se borran';
    END IF;
    IF OLD.estado <> 'PENDIENTE' THEN
        RAISE EXCEPTION 'una solicitud de cambio resuelta no se modifica';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER solicitudes_cambio_inmutables
    BEFORE UPDATE OR DELETE ON solicitudes_cambio
    FOR EACH ROW EXECUTE FUNCTION solicitudes_cambio_resueltas_inmutables();

CREATE FUNCTION solicitud_aprobadores_resueltos_inmutables() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'los aprobadores de una solicitud de cambio no se borran';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM solicitudes_cambio
                    WHERE id = OLD.solicitud_id AND estado = 'PENDIENTE') THEN
        RAISE EXCEPTION 'los votos de una solicitud de cambio resuelta no se modifican';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER solicitud_aprobadores_inmutables
    BEFORE UPDATE OR DELETE ON solicitud_aprobadores
    FOR EACH ROW EXECUTE FUNCTION solicitud_aprobadores_resueltos_inmutables();

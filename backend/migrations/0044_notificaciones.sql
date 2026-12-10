-- Bandeja de notificaciones dentro de la web (campana de la barra superior).
--
-- Cada aviso que se envía por push o correo (ServicioNotificaciones.notificar) también queda aquí
-- para la persona, aunque no tenga push activo: así lo ve al entrar a la web. Se guarda solo lo
-- que ya llevaba el aviso (título, extracto, ruta del frontend), nunca el texto completo de la PQRS
-- ni de otro trámite. Se depura con la misma retención de los avisos push y entra en la
-- exportación y la supresión de datos del titular.
CREATE TABLE notificaciones (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid NOT NULL REFERENCES usuarios (id),
    conjunto_id uuid REFERENCES conjuntos (id),
    tipo        text NOT NULL,
    titulo      text NOT NULL,
    cuerpo      text NOT NULL,
    ruta        text NOT NULL CHECK (ruta LIKE '/%'),
    creada_en   timestamptz NOT NULL,
    leida_en    timestamptz
);
CREATE INDEX notificaciones_usuario_idx ON notificaciones (usuario_id, creada_en DESC);
CREATE INDEX notificaciones_sin_leer_idx ON notificaciones (usuario_id, conjunto_id)
    WHERE leida_en IS NULL;
CREATE INDEX notificaciones_purga_idx ON notificaciones (creada_en);

-- Residencia: si cada residente vive en su unidad, con historial.

-- Cada fila es un periodo en el que la membresía estuvo en un estado de residencia (vive o no en
-- la unidad), desde ``desde`` hasta ``hasta`` (NULL: el periodo sigue abierto). El estado vigente
-- sigue en ``membresias.reside_en_unidad``; este historial explica cómo se llegó a él.
-- ``origen``:
--   REGISTRO  la membresía se registró con ese estado (o ya existía al crear esta tabla).
--   ADMIN     la administración lo cambió con «Cambiar residencia» (motivo obligatorio).
--   ARRIENDO  el propietario dejó de residir porque se registró un arriendo vigente
--             (``arriendo_id``). Cuando ese arriendo termina, el periodo queda por confirmar
--             hasta que la administración diga si el propietario vuelve a vivir ahí.
--   HOGAR     el familiar siguió el cambio de residencia del titular de su hogar.
CREATE TABLE residencias_membresia (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL REFERENCES conjuntos (id),
    unidad_id         uuid NOT NULL,
    membresia_id      uuid NOT NULL REFERENCES membresias (id),
    reside            boolean NOT NULL,
    desde             date NOT NULL,
    hasta             date,
    origen            text NOT NULL CHECK (origen IN ('REGISTRO', 'ADMIN', 'ARRIENDO', 'HOGAR')),
    motivo            text CHECK (motivo IS NULL OR length(motivo) BETWEEN 1 AND 500),
    arriendo_id       uuid REFERENCES membresias (id),
    registrado_por_id uuid REFERENCES usuarios (id),
    registrado_en     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK (hasta IS NULL OR hasta >= desde),
    CHECK (origen <> 'ADMIN' OR motivo IS NOT NULL),
    CHECK ((origen = 'ARRIENDO') = (arriendo_id IS NOT NULL))
);
-- Un solo periodo abierto por membresía.
CREATE UNIQUE INDEX residencias_membresia_abierta_idx
    ON residencias_membresia (membresia_id) WHERE hasta IS NULL;
-- Ficha de la unidad: historial más reciente primero.
CREATE INDEX residencias_membresia_unidad_idx
    ON residencias_membresia (conjunto_id, unidad_id, desde DESC);
-- Al terminar un arriendo se buscan los propietarios que salieron por él.
CREATE INDEX residencias_membresia_arriendo_idx
    ON residencias_membresia (arriendo_id) WHERE arriendo_id IS NOT NULL;

-- Las membresías de residente que ya existen arrancan su historial con su estado actual. Las
-- terminadas quedan cerradas en su fecha de fin.
INSERT INTO residencias_membresia (conjunto_id, unidad_id, membresia_id, reside, desde, hasta,
                                   origen, registrado_por_id, registrado_en)
SELECT m.conjunto_id, m.unidad_id, m.id, m.reside_en_unidad, m.fecha_inicio,
       CASE WHEN NOT m.activo THEN m.fecha_fin END, 'REGISTRO', m.invitado_por_id, m.invitado_en
  FROM membresias m
 WHERE m.rol = 'RESIDENT' AND m.unidad_id IS NOT NULL;

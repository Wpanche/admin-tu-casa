-- Fase 15: asambleas de copropietarios (presenciales, virtuales o mixtas) con poderes,
-- asistencia, quórum por coeficiente y votaciones (Ley 675 de 2001, arts. 37 a 46).

CREATE TABLE asambleas (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid NOT NULL REFERENCES conjuntos (id),
    tipo                  text NOT NULL CHECK (tipo IN ('ORDINARIA', 'EXTRAORDINARIA')),
    convocatoria          text NOT NULL CHECK (convocatoria IN ('PRIMERA', 'SEGUNDA')),
    modalidad             text NOT NULL CHECK (modalidad IN ('PRESENCIAL', 'VIRTUAL', 'MIXTA')),
    titulo                text NOT NULL CHECK (length(btrim(titulo)) BETWEEN 1 AND 200),
    orden_del_dia         text[] NOT NULL
                          CHECK (cardinality(orden_del_dia) BETWEEN 1 AND 40),
    fecha_hora            timestamptz NOT NULL,
    lugar                 text CHECK (lugar IS NULL OR length(btrim(lugar)) BETWEEN 1 AND 300),
    enlace_reunion        text CHECK (enlace_reunion IS NULL OR enlace_reunion ~ '^https://'),
    sistema_votacion      text NOT NULL CHECK (sistema_votacion IN ('COEFICIENTE', 'UNIDAD')),
    max_poderes           integer CHECK (max_poderes IS NULL OR max_poderes BETWEEN 1 AND 100),
    asamblea_previa_id    uuid,
    estado                text NOT NULL DEFAULT 'CONVOCADA'
                          CHECK (estado IN ('CONVOCADA', 'EN_CURSO', 'CERRADA', 'SIN_QUORUM',
                                            'CANCELADA')),
    convocada_por_id      uuid NOT NULL REFERENCES usuarios (id),
    convocada_en          timestamptz NOT NULL,
    iniciada_en           timestamptz,
    cerrada_en            timestamptz,
    motivo_cancelacion    text CHECK (motivo_cancelacion IS NULL
                                      OR length(btrim(motivo_cancelacion)) BETWEEN 1 AND 1000),
    recordada_en          timestamptz,
    acta_archivo_id       uuid REFERENCES archivos (id),
    UNIQUE (id, conjunto_id),
    FOREIGN KEY (asamblea_previa_id, conjunto_id) REFERENCES asambleas (id, conjunto_id),
    CHECK (modalidad = 'VIRTUAL' OR lugar IS NOT NULL),
    CHECK (modalidad = 'PRESENCIAL' OR enlace_reunion IS NOT NULL),
    CHECK ((convocatoria = 'SEGUNDA') = (asamblea_previa_id IS NOT NULL)),
    -- Solo se cancela antes de empezar; «sin quórum» se declara ya instalada la reunión.
    CHECK ((estado IN ('CONVOCADA', 'CANCELADA')) = (iniciada_en IS NULL)),
    CHECK ((estado IN ('CERRADA', 'SIN_QUORUM', 'CANCELADA')) = (cerrada_en IS NOT NULL)),
    CHECK ((estado = 'CANCELADA') = (motivo_cancelacion IS NOT NULL)),
    CHECK (acta_archivo_id IS NULL OR estado = 'CERRADA')
);
CREATE INDEX asambleas_conjunto_idx ON asambleas (conjunto_id, fecha_hora DESC);
-- Una sola asamblea en curso por conjunto.
CREATE UNIQUE INDEX asambleas_en_curso_idx ON asambleas (conjunto_id) WHERE estado = 'EN_CURSO';
-- Una sola segunda convocatoria por asamblea sin quórum.
CREATE UNIQUE INDEX asambleas_segunda_idx ON asambleas (asamblea_previa_id)
    WHERE asamblea_previa_id IS NOT NULL AND estado <> 'CANCELADA';

-- Poder para representar una unidad en una asamblea. El apoderado puede tener cuenta en
-- tuCasa (vota desde la app) o no (la mesa registra su asistencia y sus votos).
CREATE TABLE poderes_asamblea (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id           uuid NOT NULL,
    asamblea_id           uuid NOT NULL,
    unidad_id             uuid NOT NULL,
    otorgado_por_id       uuid REFERENCES usuarios (id),
    apoderado_usuario_id  uuid REFERENCES usuarios (id),
    apoderado_nombre      text NOT NULL CHECK (length(btrim(apoderado_nombre)) BETWEEN 1 AND 200),
    apoderado_documento   text NOT NULL
                          CHECK (apoderado_documento ~ '^[0-9A-Za-z-]{3,20}$'),
    documento_archivo_id  uuid REFERENCES archivos (id),
    registrado_por_id     uuid NOT NULL REFERENCES usuarios (id),
    registrado_en         timestamptz NOT NULL,
    revocado_en           timestamptz,
    FOREIGN KEY (asamblea_id, conjunto_id) REFERENCES asambleas (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    -- El poder lo otorga el propietario desde la app o llega firmado en papel.
    CHECK (otorgado_por_id IS NOT NULL OR documento_archivo_id IS NOT NULL)
);
CREATE UNIQUE INDEX poderes_vigente_idx ON poderes_asamblea (asamblea_id, unidad_id)
    WHERE revocado_en IS NULL;
CREATE INDEX poderes_apoderado_idx ON poderes_asamblea (asamblea_id, apoderado_usuario_id)
    WHERE revocado_en IS NULL;

-- Asistencia por unidad. Un retiro cierra la fila; volver a entrar abre otra, así queda la
-- historia del quórum durante toda la sesión.
CREATE TABLE asistencias_asamblea (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL,
    asamblea_id       uuid NOT NULL,
    unidad_id         uuid NOT NULL,
    representacion    text NOT NULL CHECK (representacion IN ('PROPIETARIO', 'APODERADO')),
    poder_id          uuid REFERENCES poderes_asamblea (id),
    usuario_id        uuid REFERENCES usuarios (id),
    -- Coeficiente de la unidad al llegar: el quórum no cambia si después se edita.
    coeficiente       numeric(7, 4) NOT NULL CHECK (coeficiente > 0),
    registrada_por_id uuid NOT NULL REFERENCES usuarios (id),
    llegada_en        timestamptz NOT NULL,
    retiro_en         timestamptz,
    FOREIGN KEY (asamblea_id, conjunto_id) REFERENCES asambleas (id, conjunto_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    CHECK ((representacion = 'APODERADO') = (poder_id IS NOT NULL)),
    CHECK (retiro_en IS NULL OR retiro_en >= llegada_en)
);
CREATE UNIQUE INDEX asistencias_presente_idx ON asistencias_asamblea (asamblea_id, unidad_id)
    WHERE retiro_en IS NULL;
CREATE INDEX asistencias_asamblea_idx ON asistencias_asamblea (asamblea_id, llegada_en);

CREATE TABLE votaciones_asamblea (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id      uuid NOT NULL,
    asamblea_id      uuid NOT NULL,
    orden            integer NOT NULL CHECK (orden > 0),
    enunciado        text NOT NULL CHECK (length(btrim(enunciado)) BETWEEN 1 AND 500),
    opciones         text[] NOT NULL CHECK (cardinality(opciones) BETWEEN 2 AND 10),
    mayoria          text NOT NULL CHECK (mayoria IN ('SIMPLE', 'CALIFICADA_70')),
    estado           text NOT NULL DEFAULT 'PREPARADA'
                     CHECK (estado IN ('PREPARADA', 'ABIERTA', 'CERRADA')),
    creada_por_id    uuid NOT NULL REFERENCES usuarios (id),
    creada_en        timestamptz NOT NULL,
    abierta_en       timestamptz,
    cerrada_en       timestamptz,
    -- Quórum al abrir y al cerrar (unidades y peso presentes): constancia para el acta.
    presentes_apertura   integer,
    peso_apertura        numeric(9, 4),
    presentes_cierre     integer,
    peso_cierre          numeric(9, 4),
    FOREIGN KEY (asamblea_id, conjunto_id) REFERENCES asambleas (id, conjunto_id),
    UNIQUE (asamblea_id, orden),
    UNIQUE (id, asamblea_id),
    CHECK ((estado = 'PREPARADA') = (abierta_en IS NULL)),
    CHECK ((estado = 'CERRADA') = (cerrada_en IS NOT NULL)),
    CHECK ((abierta_en IS NULL) = (peso_apertura IS NULL AND presentes_apertura IS NULL)),
    CHECK ((cerrada_en IS NULL) = (peso_cierre IS NULL AND presentes_cierre IS NULL))
);
-- Una sola votación abierta por asamblea.
CREATE UNIQUE INDEX votaciones_abierta_idx ON votaciones_asamblea (asamblea_id)
    WHERE estado = 'ABIERTA';

-- Un voto por unidad y votación, con el peso que tenía al votar. No se cambia.
CREATE TABLE votos_asamblea (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id       uuid NOT NULL,
    asamblea_id       uuid NOT NULL,
    votacion_id       uuid NOT NULL,
    unidad_id         uuid NOT NULL,
    opcion            integer NOT NULL CHECK (opcion >= 0),
    peso              numeric(7, 4) NOT NULL CHECK (peso > 0),
    asistencia_id     uuid NOT NULL REFERENCES asistencias_asamblea (id),
    usuario_id        uuid REFERENCES usuarios (id),
    registrado_por_id uuid NOT NULL REFERENCES usuarios (id),
    emitido_en        timestamptz NOT NULL,
    FOREIGN KEY (votacion_id, asamblea_id) REFERENCES votaciones_asamblea (id, asamblea_id),
    FOREIGN KEY (unidad_id, conjunto_id) REFERENCES unidades (id, conjunto_id),
    UNIQUE (votacion_id, unidad_id)
);

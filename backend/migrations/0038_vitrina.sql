-- Vitrina pública del conjunto (README, 6.30): la página sin login que el conjunto publica en el
-- dominio principal de tuCasa (/c/<direccion>), con su ficha, fotos y vacantes. La administra el
-- ADMIN del conjunto; nada se publica hasta que la enciende.

CREATE TABLE vitrinas (
    conjunto_id       uuid PRIMARY KEY REFERENCES conjuntos (id),
    -- Parte de la URL pública: minúsculas, números y guiones, sin guion al inicio ni al final.
    direccion_web     text NOT NULL UNIQUE
                      CHECK (direccion_web ~ '^[a-z0-9]([a-z0-9-]{1,58}[a-z0-9])$'),
    publicada         boolean NOT NULL DEFAULT false,
    descripcion       text NOT NULL DEFAULT '' CHECK (length(descripcion) <= 4000),
    -- Lo que ofrece el conjunto (piscina, portería 24 horas, parqueadero de visitantes...).
    servicios         text[] NOT NULL DEFAULT '{}'
                      CHECK (cardinality(servicios) <= 30),
    -- La dirección física es del conjunto (tabla conjuntos); aquí solo se decide si se muestra.
    mostrar_direccion boolean NOT NULL DEFAULT true,
    correo_contacto   text CHECK (correo_contacto IS NULL OR correo_contacto ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    telefono_contacto text CHECK (telefono_contacto IS NULL OR length(telefono_contacto) BETWEEN 7 AND 20),
    actualizada_por_id uuid NOT NULL REFERENCES usuarios (id),
    actualizada_en    timestamptz NOT NULL
);

CREATE TABLE vitrina_fotos (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id  uuid NOT NULL REFERENCES conjuntos (id),
    archivo_id   uuid NOT NULL,
    descripcion  text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 1 AND 150),
    orden        integer NOT NULL CHECK (orden >= 0),
    creado_por_id uuid NOT NULL REFERENCES usuarios (id),
    creado_en    timestamptz NOT NULL,
    FOREIGN KEY (archivo_id, conjunto_id) REFERENCES archivos (id, conjunto_id)
);
CREATE INDEX vitrina_fotos_conjunto_idx ON vitrina_fotos (conjunto_id, orden);

-- Vacantes de empleo del conjunto (vigilancia, aseo, jardinería, administración). Las hojas de
-- vida no pasan por tuCasa: la vacante dice a dónde enviarlas.
CREATE TABLE vacantes (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conjunto_id    uuid NOT NULL REFERENCES conjuntos (id),
    cargo          text NOT NULL CHECK (length(btrim(cargo)) BETWEEN 3 AND 120),
    descripcion    text NOT NULL CHECK (length(btrim(descripcion)) BETWEEN 10 AND 4000),
    tipo_contrato  text NOT NULL CHECK (tipo_contrato IN
                       ('TERMINO_INDEFINIDO', 'TERMINO_FIJO', 'OBRA_LABOR', 'PRESTACION_SERVICIOS', 'MEDIO_TIEMPO')),
    salario        bigint CHECK (salario IS NULL OR salario > 0),
    como_postular  text NOT NULL CHECK (length(btrim(como_postular)) BETWEEN 5 AND 500),
    cierra         date NOT NULL,
    cerrada_en     timestamptz,
    creada_por_id  uuid NOT NULL REFERENCES usuarios (id),
    creada_en      timestamptz NOT NULL,
    actualizada_en timestamptz NOT NULL
);
CREATE INDEX vacantes_conjunto_idx ON vacantes (conjunto_id, cierra DESC);

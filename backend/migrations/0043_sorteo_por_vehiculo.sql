-- Sorteo de parqueaderos por vehículo (README, 6.33).
--
-- El residente marca qué vehículos solicitan parqueadero; la administración y el consejo fijan
-- cuántos vehículos de cada tipo puede inscribir una unidad y si quedan fuera las unidades con
-- saldo vencido. Al publicar el compromiso, el sistema arma la lista con los vehículos aprobados,
-- con documentos vigentes y que solicitan parqueadero; cada celda se sortea entre los vehículos
-- de su mismo tipo.

ALTER TABLE vehiculos
    ADD COLUMN solicita_parqueadero boolean NOT NULL DEFAULT false;
CREATE INDEX vehiculos_solicitan_idx ON vehiculos (conjunto_id, unidad_id, tipo)
    WHERE activo AND solicita_parqueadero;

ALTER TABLE configuracion_parqueaderos
    ADD COLUMN cupo_sorteo_carro integer NOT NULL DEFAULT 1
        CHECK (cupo_sorteo_carro BETWEEN 0 AND 10),
    ADD COLUMN cupo_sorteo_moto integer NOT NULL DEFAULT 1
        CHECK (cupo_sorteo_moto BETWEEN 0 AND 10),
    ADD COLUMN cupo_sorteo_bicicleta integer NOT NULL DEFAULT 1
        CHECK (cupo_sorteo_bicicleta BETWEEN 0 AND 10),
    ADD COLUMN excluir_morosos_sorteo boolean NOT NULL DEFAULT false;

-- Los sorteos anteriores eran por vivienda; los nuevos guardan, por cada vehículo, su unidad y su
-- tipo, y el tipo de cada celda, tal como entraron a la lista canónica.
ALTER TABLE compromisos_sorteo_parqueaderos
    ADD COLUMN algoritmo text NOT NULL DEFAULT 'python-random-mt19937-shuffle-v1',
    ADD COLUMN vehiculos jsonb,
    ADD COLUMN tipos_celdas jsonb,
    ADD CONSTRAINT compromisos_parqueaderos_por_vehiculo
        CHECK ((vehiculos IS NULL) = (tipos_celdas IS NULL));
ALTER TABLE sorteos_parqueaderos
    ADD COLUMN vehiculos jsonb,
    ADD COLUMN tipos_celdas jsonb,
    ADD CONSTRAINT sorteos_parqueaderos_por_vehiculo
        CHECK ((vehiculos IS NULL) = (tipos_celdas IS NULL));

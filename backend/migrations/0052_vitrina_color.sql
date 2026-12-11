-- Color principal de la página pública del conjunto. NULL deja el verde de tuCasa; con un color,
-- la página arma con él los demás tonos (botones, fondos e íconos) en modo claro y oscuro.

ALTER TABLE vitrinas
    ADD COLUMN color_principal text CHECK (color_principal ~ '^#[0-9a-f]{6}$');

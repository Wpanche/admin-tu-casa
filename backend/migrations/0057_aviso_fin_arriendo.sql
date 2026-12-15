-- Fin del arriendo (README, sección 6.2): aviso de vencimiento y «Mis datos» del ex ocupante.
--
-- Unos días antes de que termine un arriendo, el arrendatario, los propietarios de la unidad y
-- la administración reciben un aviso. Se guarda la fecha de fin para la que ya se avisó: el
-- aviso no se repite, y si el arriendo se prorroga, la nueva fecha de fin tendrá su propio aviso.
ALTER TABLE membresias ADD COLUMN aviso_vencimiento_para date;

-- Quien terminó su residencia queda sin conjuntos (usuarios.activo = false), pero conserva el
-- ingreso a su perfil y a «Mis datos» (Ley 1581): sigue siendo titular de sus datos. Las cuentas
-- que desactivó la administración o que se suprimieron no lo tienen.
ALTER TABLE usuarios ADD COLUMN acceso_solo_titular boolean NOT NULL DEFAULT false;
ALTER TABLE usuarios ADD CONSTRAINT usuarios_solo_titular_inactivo
    CHECK (NOT (activo AND acceso_solo_titular));

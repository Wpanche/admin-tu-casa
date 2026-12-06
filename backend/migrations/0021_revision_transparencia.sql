-- Revisión del módulo de transparencia: auditores, alertas, contabilidad e informes.
--
-- Un turno de auditoría se revoca cuando el auditor deja de ser elegible durante el turno
-- (vendió la unidad o asumió un rol de administración, consejo o revisoría): pierde el rol
-- AUDITOR. El turno revocado ya fue aceptado, así que cumple la regla de ``aceptado_en``.
ALTER TABLE turnos_auditoria DROP CONSTRAINT turnos_auditoria_estado_check;
ALTER TABLE turnos_auditoria ADD CONSTRAINT turnos_auditoria_estado_check CHECK (estado IN (
    'ASIGNADO', 'ACEPTADO', 'DECLINADO', 'CERRADO', 'SIN_CIERRE', 'REVOCADO'));

-- Las alertas de exoneración alta describían el cobro con la placa del visitante, que
-- sobrevivía a la anonimización del cobro (Ley 1581). Ahora se describen con el consecutivo
-- del cobro y el motivo; las existentes se reescriben igual. Se conserva el texto anterior al
-- paréntesis («Exoneración de parqueadero por $X el DD/MM/AAAA»), que no tiene la placa.
UPDATE alertas_control a
   SET descripcion = split_part(a.descripcion, ' (', 1) || ' (cobro ' || k.anio || '-'
                     || lpad(k.numero::text, 6, '0') || ': '
                     || regexp_replace(btrim(coalesce(k.motivo_exoneracion, '')), '\s+', ' ', 'g')
                     || ').'
  FROM cobros_parqueadero k
 WHERE a.tipo = 'EXONERACION_ALTA' AND k.id = a.entidad_id AND k.conjunto_id = a.conjunto_id
   AND a.descripcion LIKE 'Exoneración de parqueadero por % (%';

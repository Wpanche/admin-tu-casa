import type { Rol } from '../core/api/tipos';

export const NOMBRE_ROL: Record<Rol, string> = {
  ADMIN: 'Administración',
  CONSEJO: 'Consejo de administración',
  AUDITOR: 'Auditoría',
  REVISOR_FISCAL: 'Revisoría fiscal',
  GUARD: 'Portería',
  RESIDENT: 'Residente',
};

import { computed, inject, Injectable, signal } from '@angular/core';
import { CuentaApi } from '../api/cuenta-api';
import type { Membresia, Perfil, Rol } from '../api/tipos';

const CLAVE_CONJUNTO = 'tucasa.conjuntoActivo';

/** Órganos de control: consultan en solo lectura lo que gestiona la administración. */
export const ROLES_CONTROL: readonly Rol[] = ['CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'];
const ROLES_FICHA_COMPLETA: readonly Rol[] = ['ADMIN', ...ROLES_CONTROL];

export interface ConjuntoDelUsuario {
  readonly id: string;
  readonly nombre: string;
}

/** Perfil del usuario autenticado y conjunto en el que está trabajando. */
@Injectable({ providedIn: 'root' })
export class SesionService {
  private readonly api = inject(CuentaApi);

  readonly perfil = signal<Perfil | null>(null);
  private readonly conjuntoElegido = signal<string | null>(leerPreferencia());

  readonly conjuntos = computed<ConjuntoDelUsuario[]>(() => {
    const vistos = new Map<string, string>();
    for (const m of this.perfil()?.membresias ?? []) vistos.set(m.conjuntoId, m.conjuntoNombre);
    return [...vistos].map(([id, nombre]) => ({ id, nombre }));
  });

  readonly conjuntoActivoId = computed<string | null>(() => {
    const conjuntos = this.conjuntos();
    const elegido = this.conjuntoElegido();
    if (elegido && conjuntos.some((c) => c.id === elegido)) return elegido;
    return conjuntos[0]?.id ?? null;
  });

  readonly conjuntoActivo = computed(
    () => this.conjuntos().find((c) => c.id === this.conjuntoActivoId()) ?? null,
  );

  readonly membresiasActivas = computed<Membresia[]>(() =>
    (this.perfil()?.membresias ?? []).filter((m) => m.conjuntoId === this.conjuntoActivoId()),
  );

  readonly roles = computed<ReadonlySet<Rol>>(
    () => new Set(this.membresiasActivas().map((m) => m.rol)),
  );

  /** Propietario de alguna unidad del conjunto activo (no arrendatario ni familiar). */
  readonly esPropietario = computed(() =>
    this.membresiasActivas().some((m) => m.rol === 'RESIDENT' && m.tipoResidente === 'PROPIETARIO'),
  );

  /** Vive en alguna unidad del conjunto activo (el propietario no residente, no). */
  readonly habitaUnidad = computed(() =>
    this.membresiasActivas().some((m) => m.rol === 'RESIDENT' && m.resideEnUnidad),
  );

  /**
   * Ve las finanzas de alguna unidad del conjunto activo: el propietario y el arrendatario
   * siempre; el familiar, si su titular se lo permite (lo dice el API en ``veFinanzas``).
   */
  readonly veFinanzas = computed(() =>
    this.membresiasActivas().some((m) => m.rol === 'RESIDENT' && m.veFinanzas),
  );

  /** Tiene un poder vigente para alguna asamblea del conjunto activo (entra aunque no sea propietario). */
  readonly tienePoderAsamblea = computed(() => {
    const conjunto = this.conjuntoActivoId();
    return !!conjunto && (this.perfil()?.conjuntosConPoder ?? []).includes(conjunto);
  });

  readonly superAdmin = computed(() => this.perfil()?.superAdmin ?? false);

  /**
   * Si puede abrir el detalle de la unidad: la administración, los órganos de control (en solo
   * lectura) y quien tiene una membresía de residente en ella. El guarda ve solo el listado.
   */
  puedeVerUnidad(unidadId: string): boolean {
    return (
      this.tieneRol(...ROLES_FICHA_COMPLETA) ||
      this.membresiasActivas().some((m) => m.rol === 'RESIDENT' && m.unidadId === unidadId)
    );
  }

  /** Órgano de control sin la administración: consulta, pero no cambia nada. */
  readonly soloControl = computed(
    () => !this.roles().has('ADMIN') && ROLES_CONTROL.some((r) => this.roles().has(r)),
  );

  tieneRol(...roles: Rol[]): boolean {
    const propios = this.roles();
    return roles.some((r) => propios.has(r));
  }

  async cargar(): Promise<Perfil> {
    const perfil = await this.api.perfil();
    this.perfil.set(perfil);
    return perfil;
  }

  async asegurar(): Promise<Perfil> {
    return this.perfil() ?? this.cargar();
  }

  elegirConjunto(id: string): void {
    this.conjuntoElegido.set(id);
    guardarPreferencia(id);
  }

  limpiar(): void {
    this.perfil.set(null);
  }
}

function leerPreferencia(): string | null {
  try {
    return localStorage.getItem(CLAVE_CONJUNTO);
  } catch {
    return null;
  }
}

function guardarPreferencia(id: string): void {
  try {
    localStorage.setItem(CLAVE_CONJUNTO, id);
  } catch {
    // Sin almacenamiento disponible: la elección dura solo esta sesión.
  }
}

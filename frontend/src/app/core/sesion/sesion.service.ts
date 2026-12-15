import { computed, inject, Injectable, signal } from '@angular/core';
import { CuentaApi } from '../api/cuenta-api';
import type { Membresia, Perfil, Rol } from '../api/tipos';

const CLAVE_CONJUNTO = 'tucasa.conjuntoActivo';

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

  readonly superAdmin = computed(() => this.perfil()?.superAdmin ?? false);

  /**
   * Si puede abrir el detalle de la unidad: la administración y quien tiene una membresía de
   * residente en ella. El API responde 404 a los demás (el guarda y el control ven solo el
   * listado).
   */
  puedeVerUnidad(unidadId: string): boolean {
    return (
      this.tieneRol('ADMIN') ||
      this.membresiasActivas().some((m) => m.rol === 'RESIDENT' && m.unidadId === unidadId)
    );
  }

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

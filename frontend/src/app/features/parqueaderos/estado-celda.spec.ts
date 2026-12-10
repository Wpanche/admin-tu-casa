import { describe, expect, it } from 'vitest';
import type { Acceso, CeldaMapa } from '../../core/api/tipos';
import {
  agruparPorZona,
  contarPorEstado,
  estadoVisible,
  debeReubicar,
  duracion,
  hayCobrosEnCurso,
  minutosDesde,
  normalizarPlaca,
  pesos,
  resumirCambios,
  urlComprobante,
  visitantesSinCelda,
} from './estado-celda';

function celda(
  parcial: { codigo: string; zona?: string } & Partial<Omit<CeldaMapa, 'celda'>>,
): CeldaMapa {
  return {
    celda: {
      id: `id-${parcial.codigo}`,
      codigo: parcial.codigo,
      zona: parcial.zona ?? 'Sótano 1',
      tipoVehiculo: 'CARRO',
      categoria: 'VISITANTE',
      unidadPrivadaId: null,
      unidadPrivadaEtiqueta: null,
      fueraDeServicio: false,
      motivoFueraServicio: null,
    },
    estado: parcial.estado ?? 'LIBRE',
    asignacion: parcial.asignacion ?? null,
    ocupacion: parcial.ocupacion ?? null,
    prestamo: null,
    aviso: parcial.aviso ?? null,
    enCurso: parcial.enCurso ?? null,
  };
}

function ocupacion(
  tipo: 'VISITANTE' | 'RESIDENTE',
  registroAccesoId: string | null = null,
): NonNullable<CeldaMapa['ocupacion']> {
  return {
    id: 'o1',
    parqueaderoId: 'p1',
    tipo,
    unidadId: 'u1',
    unidadEtiqueta: 'Torre 1 101',
    registroAccesoId,
    vehiculoId: null,
    placa: 'ABC123',
    tipoVehiculo: 'CARRO',
    inicio: '2026-12-03T10:00:00Z',
    finPrevisto: null,
    fin: null,
    excedida: false,
  };
}

function acceso(id: string, parcial: Partial<Acceso> = {}): Acceso {
  return {
    id,
    unidadId: 'u1',
    unidadEtiqueta: 'Torre 1 101',
    guardaNombre: 'Guarda',
    autorizacionId: null,
    tipo: 'VISITANTE',
    nombrePersona: 'Ana',
    documento: null,
    placa: 'XYZ987',
    metodoValidacion: 'QR',
    documentoVerificado: true,
    observaciones: null,
    horaEntrada: '2026-12-03T10:00:00Z',
    horaSalida: null,
    ...parcial,
  } as Acceso;
}

describe('estado-celda', () => {
  it('formatea pesos colombianos con punto de miles', () => {
    expect(pesos(0)).toBe('$0');
    expect(pesos(600)).toBe('$600');
    expect(pesos(6000)).toBe('$6.000');
    expect(pesos(1234567)).toBe('$1.234.567');
    expect(pesos(-2500)).toBe('-$2.500');
  });

  it('calcula minutos y duraciones legibles', () => {
    const inicio = '2026-12-03T10:00:00Z';
    expect(minutosDesde(inicio, Date.parse('2026-12-03T10:59:59Z'))).toBe(59);
    expect(minutosDesde(inicio, Date.parse('2026-12-03T09:00:00Z'))).toBe(0);
    expect(duracion(25)).toBe('25 min');
    expect(duracion(65)).toBe('1 h 05 min');
  });

  it('normaliza placas', () => {
    expect(normalizarPlaca(' abc-12 3 ')).toBe('ABC123');
  });

  it('agrupa por zona en orden natural', () => {
    const zonas = agruparPorZona([
      celda({ codigo: 'P10', zona: 'B' }),
      celda({ codigo: 'P2', zona: 'B' }),
      celda({ codigo: 'P1', zona: 'A' }),
    ]);
    expect(zonas.map((z) => z.zona)).toEqual(['A', 'B']);
    expect(zonas[1].celdas.map((c) => c.celda.codigo)).toEqual(['P2', 'P10']);
  });

  it('pide reubicar solo cuando un visitante ocupa la celda de un residente que llega', () => {
    const aviso = {
      id: 'a1',
      parqueaderoId: 'p1',
      unidadEtiqueta: 'Torre 1 101',
      horaEstimada: '2026-12-03T11:00:00Z',
      venceEn: '2026-12-03T11:30:00Z',
      estado: 'ACTIVO' as const,
      celdaOcupada: true,
    };
    expect(debeReubicar(celda({ codigo: 'P1', aviso, ocupacion: ocupacion('VISITANTE') }))).toBe(
      true,
    );
    expect(debeReubicar(celda({ codigo: 'P1', aviso, ocupacion: ocupacion('RESIDENTE') }))).toBe(
      false,
    );
    expect(debeReubicar(celda({ codigo: 'P1', aviso }))).toBe(false);
    expect(
      debeReubicar(
        celda({
          codigo: 'P1',
          aviso: { ...aviso, estado: 'VENCIDO' },
          ocupacion: ocupacion('VISITANTE'),
        }),
      ),
    ).toBe(false);
  });

  it('lista visitantes adentro que aún no tienen celda', () => {
    const celdas = [celda({ codigo: 'P1', ocupacion: ocupacion('VISITANTE', 'a1') })];
    const accesos = [
      acceso('a1'),
      acceso('a2'),
      acceso('a3', { tipo: 'DOMICILIO' }),
      acceso('a4', { horaSalida: '2026-12-03T11:00:00Z' }),
    ];
    expect(visitantesSinCelda(accesos, celdas).map((a) => a.id)).toEqual(['a2']);
  });

  it('detecta cobros en curso y cuenta estados', () => {
    const celdas = [
      celda({ codigo: 'P1' }),
      celda({
        codigo: 'P2',
        estado: 'OCUPADA_VISITANTE',
        enCurso: { valor: 2000, minutos: 40, minutosGratisRestantes: 0 },
      }),
    ];
    expect(hayCobrosEnCurso(celdas)).toBe(true);
    expect(hayCobrosEnCurso([celdas[0]])).toBe(false);
    const cuenta = contarPorEstado(celdas);
    expect(cuenta.LIBRE).toBe(1);
    expect(cuenta.OCUPADA_VISITANTE).toBe(1);
    expect(cuenta.FUERA_DE_SERVICIO).toBe(0);
  });

  it('muestra como asignada la celda vacía que tiene dueño por sorteo', () => {
    const asignacion = {
      id: 'a1',
      parqueaderoId: 'id-C-01',
      unidadId: 'u1',
      unidadEtiqueta: 'Torre 1 101',
      vehiculoId: null,
      origen: 'SORTEO' as const,
      sorteoId: 's1',
      fechaInicio: '2026-12-10T12:00:00Z',
      vigenteHasta: '2026-12-31',
    };
    const asignada = celda({ codigo: 'C-01', asignacion });
    const ocupada = celda({
      codigo: 'C-02',
      asignacion,
      estado: 'OCUPADA_RESIDENTE',
      ocupacion: ocupacion('RESIDENTE'),
    });
    expect(estadoVisible(asignada)).toBe('ASIGNADA');
    expect(estadoVisible(ocupada)).toBe('OCUPADA_RESIDENTE');
    expect(estadoVisible(celda({ codigo: 'V-01' }))).toBe('LIBRE');
    const cuenta = contarPorEstado([asignada, ocupada, celda({ codigo: 'V-01' })]);
    expect(cuenta.ASIGNADA).toBe(1);
    expect(cuenta.LIBRE).toBe(1);
  });

  it('arma el enlace del comprobante', () => {
    expect(urlComprobante('https://app.tucasa.co/', 'abc')).toBe(
      'https://app.tucasa.co/comprobante/abc',
    );
  });

  it('resume para el lector de pantalla solo las celdas que cambiaron', () => {
    const antes = [celda({ codigo: 'V-01' }), celda({ codigo: 'V-02' })];
    expect(resumirCambios(antes, antes)).toBe('');
    const despues = [
      celda({ codigo: 'V-01' }),
      celda({ codigo: 'V-02', estado: 'FUERA_DE_SERVICIO' }),
    ];
    expect(resumirCambios(antes, despues)).toBe('V-02: Fuera de servicio.');
    const muchas = ['A', 'B', 'C', 'D', 'E'].map((c) => celda({ codigo: c }));
    const cambiadas = muchas.map((c) => ({ ...c, estado: 'FUERA_DE_SERVICIO' as const }));
    expect(resumirCambios(muchas, cambiadas)).toMatch(/^A: .*\. Y 2 cambios más\.$/);
  });
});

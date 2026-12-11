/**
 * Ícono de Material Symbols para un servicio que la administración escribió a mano
 * («Piscina climatizada», «Portería 24 horas»…). Se busca por palabras clave sin tildes ni
 * mayúsculas; lo que no se reconoce lleva un visto genérico.
 */
const ICONOS: readonly (readonly [RegExp, string])[] = [
  [/piscina|jacuzzi/, 'pool'],
  [/gimnasio|gym/, 'fitness_center'],
  [/sauna|turco|spa/, 'hot_tub'],
  [/futbol|microfutbol/, 'sports_soccer'],
  [/baloncesto|basquet/, 'sports_basketball'],
  [/squash|tenis|cancha|polideportivo/, 'sports_tennis'],
  [/infantil|ninos|juegos/, 'toys'],
  [/bbq|asado|parrilla/, 'outdoor_grill'],
  [/salon|comunal|social|eventos/, 'celebration'],
  [/porteria|vigilancia|seguridad|cctv|camaras/, 'security'],
  [/parqueadero|garaje|estacionamiento/, 'local_parking'],
  [/bicicleta|cicla/, 'pedal_bike'],
  [/mascota|perro|canino/, 'pets'],
  [/ascensor/, 'elevator'],
  [/coworking|estudio|biblioteca/, 'work'],
  [/terraza|mirador/, 'deck'],
  [/sendero|trote|caminar/, 'directions_walk'],
  [/verde|jardin|parque|bosque/, 'park'],
  [/planta electrica|planta de emergencia|energia/, 'bolt'],
  [/lavanderia/, 'local_laundry_service'],
  [/cine|teatro/, 'theaters'],
  [/wifi|internet/, 'wifi'],
];

export function iconoServicio(servicio: string): string {
  const texto = servicio.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  return ICONOS.find(([patron]) => patron.test(texto))?.[1] ?? 'check_circle';
}

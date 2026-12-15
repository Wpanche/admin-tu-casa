/**
 * Foto de la galería que va de portada en el encabezado de la página pública del conjunto: la
 * que eligió la administración o, si no eligió (o ya no existe), la primera de la galería.
 * La usan el editor del portal y la página pública, para que muestren la misma.
 */
export function fotoDePortada(v: {
  readonly fotos: readonly { readonly id: string }[];
  readonly fotoPortadaId?: string | null;
}): string | null {
  const elegida = v.fotoPortadaId ? v.fotos.find((f) => f.id === v.fotoPortadaId) : undefined;
  return elegida?.id ?? v.fotos[0]?.id ?? null;
}

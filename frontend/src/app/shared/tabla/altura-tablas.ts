/** Alto mínimo para que valga la pena desplazar la tabla por dentro (en px, 18rem). */
const ALTO_MINIMO = 288;

/** Alto de lo que sigue a `elemento` dentro de `hasta` (hermanos posteriores en cada nivel). */
function altoPosterior(elemento: HTMLElement, hasta: HTMLElement): number {
  let alto = 0;
  for (let nodo: HTMLElement | null = elemento; nodo && nodo !== hasta; nodo = nodo.parentElement) {
    const estilo = getComputedStyle(nodo);
    alto += parseFloat(estilo.marginBottom) || 0;
    for (let hermano = nodo.nextElementSibling; hermano; hermano = hermano.nextElementSibling) {
      const margenes = getComputedStyle(hermano);
      // Lo que va fuera del flujo no queda debajo: las pestañas inactivas de un mat-tab-group se
      // superponen a la activa con position: absolute y tienen su mismo alto.
      if (margenes.position === 'absolute' || margenes.position === 'fixed') continue;
      const caja = hermano.getBoundingClientRect();
      alto += caja.height + (parseFloat(margenes.marginTop) || 0) + (parseFloat(margenes.marginBottom) || 0);
    }
    if (nodo.parentElement && nodo.parentElement !== hasta) {
      const padre = getComputedStyle(nodo.parentElement);
      alto += (parseFloat(padre.paddingBottom) || 0) + (parseFloat(padre.borderBottomWidth) || 0);
    }
  }
  return alto;
}

/**
 * Un solo desplazamiento por pantalla. Si la página tiene una sola tabla, esa tabla llega justo
 * hasta el borde inferior de la ventana (descontando lo que va arriba y abajo de ella) y se
 * desplaza por dentro con el encabezado fijo, sin que la página se desplace. Con varias tablas,
 * o si no queda espacio suficiente, las tablas no limitan su alto y solo se desplaza la página.
 *
 * `desplazable` es el elemento que desplaza la página (el contenido del menú lateral) y
 * `contenido` el `<main>` que contiene las pantallas. Devuelve la función que deja de observar.
 */
export function ajustarAlturaDeTablas(desplazable: HTMLElement, contenido: HTMLElement): () => void {
  let cuadro = 0;

  const ajustar = (): void => {
    cuadro = 0;
    const tablas = Array.from(contenido.querySelectorAll<HTMLElement>('.tc-tabla-contenedor')).filter(
      (t) => t.offsetParent !== null,
    );
    const unica = tablas.length === 1 ? tablas[0] : null;
    for (const tabla of tablas) {
      if (tabla !== unica) tabla.style.setProperty('--tc-tabla-alto', 'none');
    }
    if (!unica) return;
    const base = desplazable.getBoundingClientRect().top - desplazable.scrollTop;
    const arriba = unica.getBoundingClientRect().top - base;
    const disponible = Math.floor(desplazable.clientHeight - arriba - altoPosterior(unica, desplazable));
    unica.style.setProperty('--tc-tabla-alto', disponible >= ALTO_MINIMO ? `${disponible}px` : 'none');
  };

  const programar = (): void => {
    if (!cuadro) cuadro = requestAnimationFrame(ajustar);
  };

  // Cambios de contenido (navegación, avisos, filas) y de tamaño de la ventana. Solo se observan
  // nodos y texto, no atributos: el ajuste escribe un atributo style y no debe volver a dispararse.
  const mutaciones = new MutationObserver(programar);
  mutaciones.observe(contenido, { childList: true, subtree: true, characterData: true });
  const tamano = new ResizeObserver(programar);
  tamano.observe(desplazable);
  tamano.observe(contenido);
  programar();

  return () => {
    mutaciones.disconnect();
    tamano.disconnect();
    if (cuadro) cancelAnimationFrame(cuadro);
  };
}

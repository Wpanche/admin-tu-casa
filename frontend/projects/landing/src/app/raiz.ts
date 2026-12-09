import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';

/** Raíz de la página pública: la de venta en «/» y la de cada conjunto en «/c/<dirección>». */
@Component({
  selector: 'tc-landing',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet],
  template: `<router-outlet />`,
})
export class Raiz {}

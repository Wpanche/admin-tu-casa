import { Component } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** Explicación plegable del coeficiente de copropiedad (Ley 675 de 2001) y su uso en el portal. */
@Component({
  selector: 'tc-ayuda-coeficiente',
  imports: [MatIconModule],
  template: `
    <details class="tc-ayuda">
      <summary>
        <mat-icon aria-hidden="true">help_outline</mat-icon>
        <span>¿Qué es el coeficiente y de dónde lo saco?</span>
        <mat-icon class="tc-ayuda-flecha" aria-hidden="true">expand_more</mat-icon>
      </summary>
      <div class="tc-ayuda-cuerpo">
        <p>
          Es el porcentaje del conjunto que le pertenece a cada unidad privada. La Ley 675 de 2001
          obliga a que el reglamento de propiedad horizontal lo fije para cada unidad, casi siempre
          según su área privada construida. Entre todas las unidades suman 100 %.
        </p>
        <h4>Para qué lo usa el portal</h4>
        <ul>
          <li>
            <strong>Pasar a operación:</strong> los coeficientes de las unidades activas deben sumar
            exactamente 100 %; así se confirma que están registradas todas.
          </li>
          <li>
            <strong>Cuota de administración:</strong> las cuotas que se cobran por coeficiente se
            reparten con ese porcentaje.
          </li>
          <li>
            <strong>Asambleas:</strong> el quórum y las mayorías se miden por coeficiente, y el voto
            pesa según él cuando el reglamento así lo dispone.
          </li>
        </ul>
        <h4>De dónde sale</h4>
        <p>
          De la tabla de coeficientes de la escritura del reglamento. No se calcula aquí y solo
          cambia si la asamblea reforma el reglamento.
        </p>
        <h4>¿Y los parqueaderos privados?</h4>
        <ul>
          <li>
            <strong>Con matrícula inmobiliaria propia:</strong> el parqueadero es una unidad privada
            más y el reglamento le da su propio coeficiente. Regístralo aquí con tipo «Parqueadero»
            y luego asócialo a su celda en Parqueaderos.
          </li>
          <li>
            <strong>Sin matrícula propia</strong> (anexo del apartamento o bien común de uso
            exclusivo): no tiene coeficiente aparte; ya va incluido en el de la unidad. No lo
            registres aquí: créalo solo como celda en Parqueaderos.
          </li>
        </ul>
      </div>
    </details>
  `,
  styles: `
    .tc-ayuda {
      margin-block: 0.5rem 0;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 12px;
      background: var(--mat-sys-surface-container-low);
    }
    summary {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.625rem 1rem;
      cursor: pointer;
      font-weight: 500;
      color: var(--mat-sys-primary);
      list-style: none;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    summary:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
      border-radius: 12px;
    }
    .tc-ayuda-flecha {
      margin-left: auto;
      transition: transform 150ms ease;
    }
    .tc-ayuda[open] .tc-ayuda-flecha {
      transform: rotate(180deg);
    }
    .tc-ayuda-cuerpo {
      padding: 0 1rem 0.75rem 2.75rem;
      font-size: 0.875rem;
      line-height: 1.5;
    }
    .tc-ayuda-cuerpo p,
    .tc-ayuda-cuerpo ul {
      margin: 0 0 0.5rem;
    }
    .tc-ayuda-cuerpo ul {
      padding-left: 1.125rem;
      list-style: disc;
    }
    .tc-ayuda-cuerpo h4 {
      margin: 0.75rem 0 0.25rem;
      font-size: 0.875rem;
      font-weight: 600;
    }
    @media (prefers-reduced-motion: reduce) {
      .tc-ayuda-flecha {
        transition: none;
      }
    }
  `,
})
export class AyudaCoeficiente {}

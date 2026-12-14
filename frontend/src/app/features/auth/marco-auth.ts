import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';

/** Marco común de las pantallas de identidad: composición editorial dividida en escritorio. */
@Component({
  selector: 'tc-marco-auth',
  imports: [MatCardModule, MatIconModule, MatProgressBarModule],
  template: `
    <div class="tc-auth-layout">
      <aside class="tc-auth-escena" aria-hidden="true">
        <img
          src="img/arquitectura-tucasa.jpg"
          alt=""
          class="tc-auth-foto"
          width="1400"
          height="788"
          fetchpriority="high"
        />
        <div class="tc-auth-velo"></div>
        <div class="tc-auth-escena-contenido">
          <div class="flex items-center gap-3">
            <span class="tc-auth-emblema">
              <mat-icon>home_work</mat-icon>
            </span>
            <div>
              <p class="tc-auth-wordmark">tuCasa</p>
              <p class="tc-auth-sub">Propiedad horizontal en Colombia</p>
            </div>
          </div>

          <div class="tc-auth-relato">
            <p class="tc-auth-cita">La administración de tu conjunto, clara para todos.</p>
            <ul class="tc-auth-pilares">
              <li><mat-icon>shield_person</mat-icon> Portería, visitantes y parqueaderos en vivo</li>
              <li><mat-icon>account_balance_wallet</mat-icon> Cartera, pagos y presupuesto trazables</li>
              <li><mat-icon>how_to_vote</mat-icon> Asambleas, consejo y transparencia</li>
            </ul>
          </div>
        </div>
      </aside>

      <main class="tc-auth-panel">
        <div class="tc-auth-columna">
          <div class="tc-auth-marca-movil" aria-hidden="true">
            <span class="tc-auth-emblema tc-chico">
              <mat-icon>home_work</mat-icon>
            </span>
            <span class="tc-auth-wordmark-movil">tuCasa</span>
          </div>

          <mat-card class="tc-tarjeta-auth tc-auth-tarjeta" appearance="outlined">
            @if (cargando()) {
              <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
            }
            <mat-card-header class="!pb-1">
              <mat-card-title
                ><h1 class="tc-auth-titulo">{{ titulo() }}</h1></mat-card-title
              >
              @if (subtitulo()) {
                <mat-card-subtitle class="!mt-1">{{ subtitulo() }}</mat-card-subtitle>
              }
            </mat-card-header>
            <mat-card-content class="!pt-4">
              <ng-content />
            </mat-card-content>
          </mat-card>

          <p class="tc-secundario tc-auth-pie">
            <mat-icon aria-hidden="true">verified_user</mat-icon>
            <span>Conexión cifrada · Portal oficial del conjunto</span>
          </p>
        </div>
      </main>
    </div>
  `,
  styles: `
    .tc-auth-layout {
      display: grid;
      min-height: 100dvh;
      background: var(--mat-sys-surface-container-low);
      @media (min-width: 960px) {
        grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
      }
    }
    .tc-auth-escena {
      position: relative;
      display: none;
      overflow: hidden;
      background: #0f2419;
      color: #f6f4ee;
      @media (min-width: 960px) {
        display: flex;
      }
    }
    .tc-auth-foto {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
      opacity: 0.72;
    }
    .tc-auth-velo {
      position: absolute;
      inset: 0;
      background: linear-gradient(
        180deg,
        rgba(12, 30, 21, 0.72) 0%,
        rgba(12, 30, 21, 0.35) 45%,
        rgba(10, 24, 17, 0.92) 100%
      );
    }
    .tc-auth-escena-contenido {
      position: relative;
      z-index: 1;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      width: 100%;
      padding: 2.75rem 3rem;
    }
    .tc-auth-emblema {
      display: grid;
      place-items: center;
      width: 2.75rem;
      height: 2.75rem;
      border-radius: 12px;
      background: linear-gradient(135deg, #7fd3a2 0%, #4ea877 100%);
      color: #0b2417;
      box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25);
      &.tc-chico {
        width: 2.25rem;
        height: 2.25rem;
        border-radius: 10px;
      }
    }
    .tc-auth-wordmark {
      margin: 0;
      font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif;
      font-size: 1.5rem;
      font-weight: 600;
      line-height: 1.05;
      color: #ffffff;
    }
    .tc-auth-sub {
      margin: 0.15rem 0 0;
      font-size: 0.85rem;
      color: #cbe2d3;
    }
    .tc-auth-relato {
      max-width: 32rem;
    }
    .tc-auth-cita {
      margin: 0 0 1.25rem;
      font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif;
      font-size: clamp(1.85rem, 1.3rem + 1.4vw, 2.5rem);
      font-weight: 600;
      line-height: 1.12;
      letter-spacing: -0.02em;
      color: #ffffff;
      text-wrap: balance;
    }
    .tc-auth-pilares {
      display: grid;
      gap: 0.625rem;
      margin: 0;
      padding: 0;
      list-style: none;
      font-size: 0.9375rem;
      color: #dcece2;
      li {
        display: flex;
        align-items: center;
        gap: 0.625rem;
      }
      mat-icon {
        width: 1.15rem;
        height: 1.15rem;
        font-size: 1.15rem;
        color: #7fd3a2;
      }
    }
    .tc-auth-panel {
      display: grid;
      place-items: center;
      padding: 2rem 1.25rem;
    }
    .tc-auth-columna {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 1.25rem;
      width: 100%;
      max-width: 440px;
    }
    .tc-auth-marca-movil {
      display: inline-flex;
      align-items: center;
      gap: 0.625rem;
      @media (min-width: 960px) {
        display: none;
      }
    }
    .tc-auth-wordmark-movil {
      font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif;
      font-size: 1.5rem;
      font-weight: 600;
      color: var(--mat-sys-on-surface);
    }
    .tc-auth-tarjeta {
      width: 100%;
      max-width: 100%;
      overflow: hidden;
      border-top: 4px solid var(--mat-sys-primary);
      box-shadow: var(--tc-sombra-2);
      padding-block: 0.625rem;
    }
    .tc-auth-titulo {
      margin: 0;
      font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif;
      font-size: 1.6rem;
      font-weight: 600;
      letter-spacing: -0.02em;
      line-height: 1.18;
    }
    .tc-auth-pie {
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      margin: 0;
      font-size: 0.8125rem;
      mat-icon {
        width: 1rem;
        height: 1rem;
        font-size: 1rem;
        color: var(--mat-sys-primary);
      }
    }
  `,
})
export class MarcoAuth {
  readonly titulo = input.required<string>();
  readonly subtitulo = input('');
  readonly cargando = input(false);
}

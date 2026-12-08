import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { MarcaVersion } from './core/version/marca-version';

@Component({
  selector: 'tc-root',
  imports: [RouterOutlet, MarcaVersion],
  template: '<router-outlet /><tc-marca-version />',
})
export class App {}

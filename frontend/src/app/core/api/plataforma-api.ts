import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Conjunto,
  ConjuntoEntrada,
  ConsejeroEntrada,
  Documento,
  Miembro,
  RevisorEntrada,
  InvitacionAdministrador,
  MembresiaCreada,
  Politica,
  PoliticaEntrada,
  PresenciaComercial,
  PrimerosPasos,
  RetencionPlataforma,
  RetencionPlataformaEntrada,
} from './tipos';

@Injectable({ providedIn: 'root' })
export class PlataformaApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/plataforma`;

  /** Lo que falta para que la plataforma quede lista; responde aun sin política aceptada. */
  primerosPasos(): Promise<PrimerosPasos> {
    return firstValueFrom(this.http.get<PrimerosPasos>(`${this.base}/primeros-pasos`));
  }

  primerosPasosConjunto(conjuntoId: string): Promise<PrimerosPasos> {
    return firstValueFrom(
      this.http.get<PrimerosPasos>(`${this.base}/conjuntos/${conjuntoId}/primeros-pasos`),
    );
  }

  politicas(): Promise<Politica[]> {
    return firstValueFrom(this.http.get<Politica[]>(`${this.base}/politicas-datos`));
  }

  publicarPolitica(entrada: PoliticaEntrada): Promise<Politica> {
    return firstValueFrom(this.http.post<Politica>(`${this.base}/politicas-datos`, entrada));
  }

  retencion(): Promise<RetencionPlataforma> {
    return firstValueFrom(this.http.get<RetencionPlataforma>(`${this.base}/retencion`));
  }

  guardarRetencion(entrada: RetencionPlataformaEntrada): Promise<RetencionPlataforma> {
    return firstValueFrom(this.http.put<RetencionPlataforma>(`${this.base}/retencion`, entrada));
  }

  /** WhatsApp, enlace de demostración y cifras públicas de la página de venta. */
  presenciaComercial(): Promise<PresenciaComercial> {
    return firstValueFrom(this.http.get<PresenciaComercial>(`${this.base}/presencia-comercial`));
  }

  guardarPresenciaComercial(entrada: PresenciaComercial): Promise<PresenciaComercial> {
    return firstValueFrom(
      this.http.put<PresenciaComercial>(`${this.base}/presencia-comercial`, entrada),
    );
  }

  conjuntos(): Promise<Conjunto[]> {
    return firstValueFrom(this.http.get<Conjunto[]>(`${this.base}/conjuntos`));
  }

  crearConjunto(entrada: ConjuntoEntrada): Promise<Conjunto> {
    return firstValueFrom(this.http.post<Conjunto>(`${this.base}/conjuntos`, entrada));
  }

  invitarAdministrador(
    conjuntoId: string,
    entrada: InvitacionAdministrador,
  ): Promise<MembresiaCreada> {
    return firstValueFrom(
      this.http.post<MembresiaCreada>(
        `${this.base}/conjuntos/${encodeURIComponent(conjuntoId)}/administradores`,
        entrada,
      ),
    );
  }

  conjunto(conjuntoId: string): Promise<Conjunto> {
    return firstValueFrom(this.http.get<Conjunto>(this.rutaConjunto(conjuntoId)));
  }

  actas(conjuntoId: string): Promise<Documento[]> {
    return firstValueFrom(this.http.get<Documento[]>(`${this.rutaConjunto(conjuntoId)}/actas`));
  }

  subirActa(
    conjuntoId: string,
    archivo: File,
    titulo: string,
    visible: boolean,
  ): Promise<Documento> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    datos.append('titulo', titulo);
    datos.append('visibleParaResidentes', String(visible));
    return firstValueFrom(
      this.http.post<Documento>(`${this.rutaConjunto(conjuntoId)}/actas`, datos),
    );
  }

  propietarios(conjuntoId: string): Promise<Miembro[]> {
    return firstValueFrom(
      this.http.get<Miembro[]>(`${this.rutaConjunto(conjuntoId)}/propietarios`),
    );
  }

  organos(conjuntoId: string): Promise<Miembro[]> {
    return firstValueFrom(this.http.get<Miembro[]>(`${this.rutaConjunto(conjuntoId)}/organos`));
  }

  registrarConsejero(conjuntoId: string, entrada: ConsejeroEntrada): Promise<Miembro> {
    return firstValueFrom(
      this.http.post<Miembro>(`${this.rutaConjunto(conjuntoId)}/consejeros`, entrada),
    );
  }

  registrarRevisor(conjuntoId: string, entrada: RevisorEntrada): Promise<Miembro> {
    return firstValueFrom(
      this.http.post<Miembro>(`${this.rutaConjunto(conjuntoId)}/revisor-fiscal`, entrada),
    );
  }

  retirarOrgano(conjuntoId: string, membresiaId: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(
        `${this.rutaConjunto(conjuntoId)}/organos/${encodeURIComponent(membresiaId)}/retirar`,
        null,
      ),
    );
  }

  /** Saca una dirección de la lista de supresión (rebote permanente o queja). */
  quitarSupresionCorreo(email: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.base}/correos-suprimidos/quitar`, { email }),
    );
  }

  private rutaConjunto(conjuntoId: string): string {
    return `${this.base}/conjuntos/${encodeURIComponent(conjuntoId)}`;
  }
}

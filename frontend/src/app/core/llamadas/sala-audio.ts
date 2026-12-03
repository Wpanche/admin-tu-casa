import { Injectable } from '@angular/core';
import type { ConexionLlamada } from '../api/tipos';

/** Fin de la conexión de audio visto desde el cliente. */
export type MotivoFin = 'LOCAL' | 'REMOTO' | 'ERROR';

export interface ConexionAudio {
  silenciar(silenciado: boolean): void;
  salir(): Promise<void>;
}

/** Sala de audio de una llamada (puerto; la implementación concreta es la de Amazon Chime). */
export abstract class SalaAudio {
  abstract conectar(
    conexion: ConexionLlamada,
    salida: HTMLAudioElement,
    alTerminar: (motivo: MotivoFin) => void,
  ): Promise<ConexionAudio>;
}

/**
 * Amazon Chime SDK: se carga solo al entrar en una llamada para no pesar en el arranque.
 * Solo audio, con el micrófono del dispositivo; no se graba.
 */
@Injectable()
export class SalaAudioChime extends SalaAudio {
  async conectar(
    conexion: ConexionLlamada,
    salida: HTMLAudioElement,
    alTerminar: (motivo: MotivoFin) => void,
  ): Promise<ConexionAudio> {
    const chime = await import('amazon-chime-sdk-js');
    const registro = new chime.ConsoleLogger('tuCasa', chime.LogLevel.WARN);
    const dispositivos = new chime.DefaultDeviceController(registro);
    const configuracion = new chime.MeetingSessionConfiguration(conexion.sala, conexion.participante);
    const sesion = new chime.DefaultMeetingSession(configuracion, registro, dispositivos);
    const audio = sesion.audioVideo;
    let salioLocal = false;

    audio.addObserver({
      audioVideoDidStop: (estado) => {
        if (salioLocal) return;
        const codigo = estado.statusCode();
        const remoto =
          codigo === chime.MeetingSessionStatusCode.MeetingEnded ||
          codigo === chime.MeetingSessionStatusCode.AudioAttendeeRemoved ||
          codigo === chime.MeetingSessionStatusCode.Left;
        alTerminar(remoto ? 'REMOTO' : 'ERROR');
      },
    });

    const microfonos = await audio.listAudioInputDevices();
    if (microfonos.length === 0) throw new Error('No se encontró un micrófono en este dispositivo.');
    await audio.startAudioInput(microfonos[0].deviceId);
    await audio.bindAudioElement(salida);
    audio.start();

    return {
      silenciar: (silenciado) => {
        if (silenciado) audio.realtimeMuteLocalAudio();
        else audio.realtimeUnmuteLocalAudio();
      },
      salir: async () => {
        salioLocal = true;
        audio.stop();
        await audio.stopAudioInput();
        audio.unbindAudioElement();
      },
    };
  }
}

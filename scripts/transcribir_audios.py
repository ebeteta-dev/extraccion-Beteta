"""
Transcribe con Whisper (faster-whisper, en CPU) los audios de audio/.

Para cada audio guarda en datos/transcripciones/:
    <nombre>.json   segmentos con inicio, fin, texto y confianza, más los
                    tramos sin voz (música, publicidad cantada o ruido)
    <nombre>.txt    la transcripción legible, con el minuto de cada segmento

Usa el detector de voz (VAD) de faster-whisper: así Whisper no "inventa"
texto sobre la música, y los tramos sin voz de más de unos segundos se anotan
como [sin voz] para revisarlos después.

Uso (desde la carpeta del proyecto):

    .venv\\Scripts\\python scripts\\transcribir_audios.py                 # modelo small
    .venv\\Scripts\\python scripts\\transcribir_audios.py --modelo base   # más rápido, menos preciso
    .venv\\Scripts\\python scripts\\transcribir_audios.py --rehacer
    .venv\\Scripts\\python scripts\\transcribir_audios.py --sin-vad      # transcribe también la música

Con --sin-vad se transcribe todo el audio, incluidas las canciones y las
cuñas de la emisora que suenan sobre música (el VAD suele saltárselas). El
resultado va a <nombre>.sin-vad.json/.txt. Ojo: sobre música Whisper inventa
frases (p. ej. "Subtítulos realizados por la comunidad de Amara.org"); la
columna prob_no_voz alta ayuda a reconocerlas.

En el i3-N300 de 8 GB, "small" es el mejor equilibrio entre calidad y tiempo;
"medium" es más preciso pero bastante más lento y usa más RAM.
"""

import argparse
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_AUDIO = RAIZ / "audio"
CARPETA_SALIDA = RAIZ / "datos" / "transcripciones"
EXTENSIONES = {".mp3", ".aac", ".ogg", ".wav", ".m4a", ".opus", ".flac"}
SIN_VOZ_MIN = 4.0  # segundos sin voz a partir de los cuales se anota un tramo


def minuto(seg):
    return f"{int(seg // 60):02d}:{int(seg % 60):02d}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modelo", default="small", help="tiny, base, small (por defecto), medium...")
    p.add_argument("--hilos", type=int, default=8, help="hilos de CPU")
    p.add_argument("--rehacer", action="store_true", help="volver a transcribir audios ya hechos")
    p.add_argument("--sin-vad", action="store_true", help="no filtrar la música: transcribir todo el audio")
    args = p.parse_args()
    sufijo = ".sin-vad" if args.sin_vad else ""

    audios = sorted(f for f in CARPETA_AUDIO.iterdir() if f.suffix.lower() in EXTENSIONES)
    if not args.rehacer:
        audios = [a for a in audios if not (CARPETA_SALIDA / f"{a.stem}{sufijo}.json").exists()]
    if not audios:
        print("No hay audios nuevos que transcribir (usa --rehacer para repetir).")
        return

    from faster_whisper import WhisperModel

    CARPETA_SALIDA.mkdir(parents=True, exist_ok=True)
    print(f"Cargando Whisper '{args.modelo}' (int8, CPU, {args.hilos} hilos)...", flush=True)
    modelo = WhisperModel(args.modelo, device="cpu", compute_type="int8", cpu_threads=args.hilos)

    for audio in audios:
        inicio = time.time()
        print(f"\nTranscribiendo {audio.name}...", flush=True)
        segmentos, info = modelo.transcribe(
            str(audio), language="es", beam_size=5, vad_filter=not args.sin_vad,
            vad_parameters={"min_silence_duration_ms": 700},
            condition_on_previous_text=False,  # evita que un error se arrastre a los segmentos siguientes
        )
        filas, fin_anterior = [], 0.0
        for s in segmentos:
            if s.start - fin_anterior >= SIN_VOZ_MIN:
                filas.append({"inicio": round(fin_anterior, 1), "fin": round(s.start, 1),
                              "texto": "[sin voz]", "sin_voz": True})
            filas.append({"inicio": round(s.start, 1), "fin": round(s.end, 1), "texto": s.text.strip(),
                          "confianza": round(float(s.avg_logprob), 3),
                          "prob_no_voz": round(float(s.no_speech_prob), 3), "sin_voz": False})
            fin_anterior = s.end
            print(f"  [{minuto(s.start)}] {s.text.strip()}", flush=True)
        if info.duration - fin_anterior >= SIN_VOZ_MIN:
            filas.append({"inicio": round(fin_anterior, 1), "fin": round(info.duration, 1),
                          "texto": "[sin voz]", "sin_voz": True})

        salida = CARPETA_SALIDA / f"{audio.stem}{sufijo}"
        Path(f"{salida}.json").write_text(json.dumps(
            {"audio": audio.name, "modelo": args.modelo, "vad": not args.sin_vad,
             "duracion": round(info.duration, 1), "segmentos": filas},
            ensure_ascii=False, indent=1), encoding="utf-8")
        Path(f"{salida}.txt").write_text(
            "\n".join(f"[{minuto(f['inicio'])}-{minuto(f['fin'])}] {f['texto']}" for f in filas) + "\n",
            encoding="utf-8")
        voz = sum(f["fin"] - f["inicio"] for f in filas if not f["sin_voz"])
        print(f"Listo {audio.name}: {info.duration / 60:.1f} min de audio, {voz / 60:.1f} min con voz, "
              f"{time.time() - inicio:.0f} s de proceso", flush=True)


if __name__ == "__main__":
    main()

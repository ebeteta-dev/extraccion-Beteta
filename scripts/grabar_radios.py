"""
Graba varias radios en vivo a la vez, a partir del catálogo
insumos-clase2/radios.csv, y guarda el audio en audio/.

Cada radio se graba en su propio hilo, al mismo tiempo que las demás. Se
guarda el flujo tal como lo envía la emisora (MP3 o AAC, sin recodificar), y
si la conexión se corta se reconecta hasta completar el tiempo pedido. Al final
mide con PyAV cuántos segundos de audio quedaron realmente en cada archivo.

Uso (desde la carpeta del proyecto):

    .venv\\Scripts\\python scripts\\grabar_radios.py --radio "Radio Condor" --radio "Radio Universo 88.3 FM"
    .venv\\Scripts\\python scripts\\grabar_radios.py --departamento Huancavelica --cantidad 2
    .venv\\Scripts\\python scripts\\grabar_radios.py --departamento Huancavelica --cantidad 2 --minutos 1

Con --departamento se eligen las primeras radios de ese departamento que
respondieron en la prueba (respondio_30nov = si).
"""

import argparse
import csv
import re
import sys
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "insumos-clase2" / "radios.csv"
CARPETA_AUDIO = RAIZ / "audio"

EXTENSIONES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/aac": ".aac",
               "audio/aacp": ".aac", "audio/x-aac": ".aac", "audio/ogg": ".ogg",
               "application/ogg": ".ogg"}


def nombre_archivo(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def grabar(radio, segundos, inicio_comun, resultado):
    """Graba una radio hasta cumplir `segundos` desde `inicio_comun`."""
    fin = inicio_comun + segundos
    base = CARPETA_AUDIO / f"{nombre_archivo(radio['medio'])}-{nombre_archivo(radio['provincia'])}"
    resultado.update(bytes=0, reconexiones=0, error=None, archivo=None, tipo=None)
    archivo = None
    try:
        while time.time() < fin:
            try:
                with requests.get(radio["stream"], stream=True, timeout=(10, 20),
                                  headers={"User-Agent": "Mozilla/5.0", "Icy-MetaData": "0"}) as r:
                    r.raise_for_status()
                    tipo = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    if not tipo.startswith(("audio", "application/ogg")):
                        raise RuntimeError(f"la dirección no entrega audio (Content-Type: {tipo or 'vacío'})")
                    if archivo is None:
                        resultado["tipo"] = tipo
                        resultado["archivo"] = base.with_suffix(EXTENSIONES.get(tipo, ".audio"))
                        archivo = resultado["archivo"].open("wb")
                    for bloque in r.iter_content(chunk_size=16384):
                        if time.time() >= fin:
                            break
                        if bloque:
                            archivo.write(bloque)
                            resultado["bytes"] += len(bloque)
            except (requests.RequestException, RuntimeError) as e:
                resultado["error"] = str(e)
                if resultado["bytes"] == 0 and isinstance(e, RuntimeError):
                    break  # no es audio: no vale la pena insistir
                if time.time() < fin:
                    resultado["reconexiones"] += 1
                    time.sleep(3)
                continue
            if time.time() < fin:  # el servidor cerró la conexión antes de tiempo
                resultado["reconexiones"] += 1
    finally:
        if archivo:
            archivo.close()


def duracion_audio(ruta):
    """Segundos de audio que se pueden decodificar del archivo."""
    import av
    try:
        with av.open(str(ruta)) as c:
            s = c.streams.audio[0]
            total = 0.0
            for paquete in c.demux(s):
                if paquete.duration and paquete.time_base:
                    total += float(paquete.duration * paquete.time_base)
            return total
    except Exception:
        return 0.0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--radio", action="append", help="nombre exacto de la radio (columna medio); repetible")
    p.add_argument("--departamento", help="elegir radios de este departamento que respondieron")
    p.add_argument("--cantidad", type=int, default=2, help="cuántas radios elegir con --departamento")
    p.add_argument("--minutos", type=float, default=5, help="minutos a grabar (por defecto 5)")
    args = p.parse_args()

    catalogo = list(csv.DictReader(CATALOGO.open(encoding="utf-8")))
    if args.radio:
        radios = [r for r in catalogo if r["medio"] in args.radio]
        faltan = set(args.radio) - {r["medio"] for r in radios}
        if faltan:
            sys.exit(f"No están en el catálogo: {', '.join(faltan)}")
    elif args.departamento:
        radios = [r for r in catalogo if r["departamento"].lower() == args.departamento.lower()
                  and r["respondio_30nov"].strip().lower() == "si"][: args.cantidad]
    else:
        sys.exit("Indica --radio o --departamento")
    if not radios:
        sys.exit("No hay radios que cumplan esa condición")

    CARPETA_AUDIO.mkdir(exist_ok=True)
    segundos = args.minutos * 60
    print(f"Grabando {len(radios)} radio(s) durante {args.minutos:g} min — inicio "
          f"{datetime.now():%H:%M:%S}", flush=True)
    for r in radios:
        print(f"  - {r['medio']} ({r['provincia']}): {r['stream']}")

    inicio = time.time()
    resultados = [{} for _ in radios]
    hilos = [threading.Thread(target=grabar, args=(r, segundos, inicio, res), daemon=True)
             for r, res in zip(radios, resultados)]
    for h in hilos:
        h.start()
    while any(h.is_alive() for h in hilos):
        time.sleep(30)
        transcurrido = time.time() - inicio
        if transcurrido < segundos:
            estado = ", ".join(f"{r['medio']}: {res.get('bytes', 0) / 1e6:.1f} MB"
                               for r, res in zip(radios, resultados))
            print(f"  [{transcurrido / 60:.1f} min] {estado}", flush=True)
    for h in hilos:
        h.join()

    print("\nResultado:")
    for r, res in zip(radios, resultados):
        dur = duracion_audio(res["archivo"]) if res.get("archivo") and res["bytes"] else 0.0
        ok = dur >= 0.9 * segundos
        estado = "GRABÓ" if ok else ("INCOMPLETA" if dur > 0 else "NO GRABÓ")
        linea = f"  {estado:10} {r['medio']} ({r['provincia']}): {dur / 60:.1f} min de audio"
        if res.get("archivo") and res["bytes"]:
            linea += f", {res['bytes'] / 1e6:.1f} MB, {res['archivo'].relative_to(RAIZ)}"
        if res.get("reconexiones"):
            linea += f", {res['reconexiones']} reconexión(es)"
        if not ok and res.get("error"):
            linea += f" — último error: {res['error']}"
        print(linea)


if __name__ == "__main__":
    main()

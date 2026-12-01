"""
OCR de los PDFs escaneados con PaddleOCR, usando varios núcleos.

Lee cada página de insumos-clase2/pdfs-escaneados, la convierte en imagen,
la pasa por PaddleOCR y guarda el texto renglón por renglón en datos/ocr/:

    datos/ocr/<nombre-del-pdf>/pagina-01.txt   texto de la página, un renglón por línea
    datos/ocr/<nombre-del-pdf>/pagina-01.json  cada fragmento detectado con su caja y confianza

Uso (desde la carpeta del proyecto):

    .venv\\Scripts\\python scripts\\ocr_pdfs.py                      # todos los PDFs
    .venv\\Scripts\\python scripts\\ocr_pdfs.py --pdf reporte-258     # solo los PDFs cuyo nombre contenga eso
    .venv\\Scripts\\python scripts\\ocr_pdfs.py --procesos 2 --dpi 200
    .venv\\Scripts\\python scripts\\ocr_pdfs.py --modelo medium       # modelos grandes (~5 veces más lento)

Cada proceso carga su propia copia de PaddleOCR (~1 GB de RAM), así que con
8 GB de RAM conviene no pasar de 3 procesos. Las páginas ya procesadas se
saltan, salvo que se use --rehacer.
"""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_PDFS = RAIZ / "insumos-clase2" / "pdfs-escaneados"
CARPETA_SALIDA = RAIZ / "datos" / "ocr"

# Estado de cada proceso trabajador (se llena una vez por proceso).
_ocr = None


# Modelos de PaddleOCR. En el i3-N300 de 8 núcleos, una página tarda ~100 s con
# "mobile" y ~510 s con "medium" (medido el 30/11/2026), con el mismo número de
# fragmentos detectados.
MODELOS = {
    "mobile": {"text_detection_model_name": "PP-OCRv5_mobile_det",
               "text_recognition_model_name": "latin_PP-OCRv5_mobile_rec"},
    "medium": {"lang": "es"},  # PP-OCRv6_medium_det / PP-OCRv6_medium_rec
}


def iniciar_trabajador(hilos, modelo):
    """Carga PaddleOCR una sola vez en cada proceso."""
    global _ocr
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    os.environ["OMP_NUM_THREADS"] = str(hilos)
    from paddleocr import PaddleOCR

    _ocr = PaddleOCR(
        **MODELOS[modelo],
        use_doc_orientation_classify=False,  # las páginas ya vienen derechas
        use_doc_unwarping=False,
        use_textline_orientation=False,
        cpu_threads=hilos,
        enable_mkldnn=False,  # con oneDNN, Paddle 3.3 en Windows falla ("ConvertPirAttribute2RuntimeAttribute")
    )


def agrupar_en_renglones(fragmentos):
    """
    Junta los fragmentos de texto que están a la misma altura en un solo renglón.

    PaddleOCR devuelve trozos sueltos (por ejemplo, cada celda de una tabla).
    Dos trozos van en el mismo renglón si sus alturas se solapan en más de la
    mitad de la altura del más bajo. Dentro del renglón se ordenan de izquierda
    a derecha y se separan con " | " cuando hay un hueco grande entre ellos
    (típico de columnas de tabla) o con un espacio si están pegados.
    """
    fragmentos = sorted(fragmentos, key=lambda f: (f["y0"] + f["y1"]) / 2)
    renglones = []
    for f in fragmentos:
        alto = f["y1"] - f["y0"]
        for r in renglones:
            solape = min(f["y1"], r["y1"]) - max(f["y0"], r["y0"])
            if solape > 0.5 * min(alto, r["y1"] - r["y0"]):
                r["frags"].append(f)
                r["y0"] = min(r["y0"], f["y0"])
                r["y1"] = max(r["y1"], f["y1"])
                break
        else:
            renglones.append({"y0": f["y0"], "y1": f["y1"], "frags": [f]})

    lineas = []
    for r in sorted(renglones, key=lambda r: r["y0"]):
        frags = sorted(r["frags"], key=lambda f: f["x0"])
        alto = r["y1"] - r["y0"]
        texto = frags[0]["texto"]
        for prev, f in zip(frags, frags[1:]):
            hueco = f["x0"] - prev["x1"]
            texto += (" | " if hueco > 1.5 * alto else " ") + f["texto"]
        lineas.append(texto)
    return lineas


def procesar_pagina(ruta_pdf, num_pagina, dpi):
    """Hace OCR de una página y escribe sus archivos. Corre dentro de un trabajador."""
    import numpy as np
    import pypdfium2 as pdfium

    inicio = time.time()
    doc = pdfium.PdfDocument(str(ruta_pdf))
    imagen = doc[num_pagina].render(scale=dpi / 72).to_pil().convert("RGB")
    doc.close()

    resultado = _ocr.predict(np.array(imagen))[0]
    fragmentos = []
    for texto, conf, caja in zip(
        resultado["rec_texts"], resultado["rec_scores"], resultado["rec_boxes"]
    ):
        if not texto.strip():
            continue
        x0, y0, x1, y1 = (int(v) for v in caja)
        fragmentos.append(
            {"texto": texto, "confianza": round(float(conf), 4),
             "x0": x0, "y0": y0, "x1": x1, "y1": y1}
        )

    lineas = agrupar_en_renglones(fragmentos)

    carpeta = CARPETA_SALIDA / ruta_pdf.stem
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"pagina-{num_pagina + 1:02d}"
    base.with_suffix(".txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    base.with_suffix(".json").write_text(
        json.dumps(
            {"pdf": ruta_pdf.name, "pagina": num_pagina + 1, "dpi": dpi,
             "ancho": imagen.width, "alto": imagen.height, "fragmentos": fragmentos},
            ensure_ascii=False, indent=1,
        ),
        encoding="utf-8",
    )
    return ruta_pdf.name, num_pagina + 1, len(lineas), time.time() - inicio


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pdf", help="procesar solo los PDFs cuyo nombre contenga este texto")
    p.add_argument("--procesos", type=int, default=3, help="procesos en paralelo (por defecto 3)")
    p.add_argument("--dpi", type=int, default=200, help="resolución para convertir la página en imagen")
    p.add_argument("--modelo", choices=MODELOS, default="mobile",
                   help="mobile (rápido, por defecto) o medium (~5 veces más lento)")
    p.add_argument("--rehacer", action="store_true", help="volver a procesar páginas ya hechas")
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # acentos correctos en la consola de Windows

    import pypdfium2 as pdfium

    pdfs = sorted(CARPETA_PDFS.glob("*.pdf"))
    if args.pdf:
        pdfs = [f for f in pdfs if args.pdf in f.name]
    if not pdfs:
        sys.exit(f"No hay PDFs que coincidan en {CARPETA_PDFS}")

    tareas = []
    for ruta in pdfs:
        n = len(pdfium.PdfDocument(str(ruta)))
        for i in range(n):
            hecho = CARPETA_SALIDA / ruta.stem / f"pagina-{i + 1:02d}.txt"
            if args.rehacer or not hecho.exists():
                tareas.append((ruta, i))
    if not tareas:
        print("Todas las páginas ya estaban procesadas (usa --rehacer para repetir).")
        return

    procesos = max(1, min(args.procesos, len(tareas)))
    hilos = max(1, (os.cpu_count() or 1) // procesos)
    print(f"{len(tareas)} páginas de {len(pdfs)} PDF(s) | {procesos} procesos x {hilos} hilos"
          f" | modelo {args.modelo} | {args.dpi} dpi", flush=True)

    inicio = time.time()
    errores = 0
    with ProcessPoolExecutor(max_workers=procesos, initializer=iniciar_trabajador,
                             initargs=(hilos, args.modelo)) as ex:
        futuros = {ex.submit(procesar_pagina, r, i, args.dpi): (r, i) for r, i in tareas}
        for k, fut in enumerate(as_completed(futuros), 1):
            ruta, i = futuros[fut]
            try:
                nombre, pag, n_lineas, seg = fut.result()
                print(f"[{k}/{len(tareas)}] {nombre} p.{pag}: {n_lineas} renglones ({seg:.0f} s)", flush=True)
            except Exception as e:  # una página fallida no detiene las demás
                errores += 1
                print(f"[{k}/{len(tareas)}] ERROR en {ruta.name} p.{i + 1}: {e}", flush=True)

    print(f"Listo en {time.time() - inicio:.0f} s. Resultados en {CARPETA_SALIDA}"
          + (f" ({errores} páginas con error)" if errores else ""))


if __name__ == "__main__":
    main()

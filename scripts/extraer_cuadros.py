"""
Arma un CSV por cada cuadro que se repite en los reportes mensuales, a partir
del OCR guardado en datos/ocr/ (los archivos pagina-NN.json de ocr_pdfs.py).

Usa la posición de cada fragmento de texto, no el .txt, para no perder celdas
vacías ni confundir columnas:
  1. corrige la leve inclinación del escaneo,
  2. agrupa los números en columnas según su posición horizontal,
  3. asigna cada número a la fila cuya etiqueta está a su altura.

Salida en datos/:
    cuadro03_conflictos_por_region.csv
    cuadro07_autoridad_competente_por_tipo.csv
    cuadro08_conflictos_nuevos_por_mes.csv
    cuadro15_conflictos_por_tipo.csv
    cuadro17_socioambientales_por_actividad.csv
    cuadro21_muertos_heridos_por_caso.csv
    cuadro22_heridos_por_mes.csv
    cuadro23_muertos_por_mes.csv

Cada CSV tiene una columna "mes" (mes del reporte, AAAA-MM). En las tablas, el
guion "-" que usa la Defensoría se guarda como 0; una celda que el OCR no
pudo leer queda vacía. Al final muestra filas por mes y avisa si las filas no
suman el TOTAL.

Uso:  .venv\\Scripts\\python scripts\\extraer_cuadros.py
"""

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_OCR = RAIZ / "datos" / "ocr"
CARPETA_SALIDA = RAIZ / "datos"

MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]

# Cuadros con filas (etiqueta a la izquierda + columnas numéricas).
CUADROS_FILAS = {
    3: ("cuadro03_conflictos_por_region", "region",
        ["total", "porcentaje", "activo", "latente"]),
    7: ("cuadro07_autoridad_competente_por_tipo", "tipo",
        ["total", "porcentaje", "gobierno_nacional", "gobierno_regional", "gobierno_local",
         "poder_judicial", "org_constitucional_autonomo", "poder_legislativo"]),
    15: ("cuadro15_conflictos_por_tipo", "tipo", ["casos", "porcentaje"]),
    17: ("cuadro17_socioambientales_por_actividad", "actividad", ["casos", "porcentaje"]),
    21: ("cuadro21_muertos_heridos_por_caso", "lugar_caso",
         ["muertos_total", "muertos_civiles", "muertos_pnp_ffaa",
          "heridos_total", "heridos_civiles", "heridos_pnp_ffaa"]),
}
# Cuadros de serie mensual (13 meses en una fila).
CUADROS_SERIE = {
    8: ("cuadro08_conflictos_nuevos_por_mes", "conflictos_nuevos"),
    22: ("cuadro22_heridos_por_mes", "heridos"),
    23: ("cuadro23_muertos_por_mes", "muertos"),
}

RE_CUADRO = re.compile(r"^Cuadro\s*N\.?\s*°?\s*(\d+)")
RE_NUMERO = re.compile(r"^-?[\d.,]+%?$|^-$")


# ---------------------------------------------------------------- utilidades

def centro(f):
    return (f["x0"] + f["x1"]) / 2, (f["y0"] + f["y1"]) / 2


def a_numero(texto):
    """'1,234' -> 1234 ; '50.3%' -> 50.3 ; '-' -> 0."""
    t = texto.strip().rstrip("%").replace(",", "")
    if t in ("-", "—", "–"):
        return 0
    try:
        v = float(t)
        return int(v) if v.is_integer() and "." not in t else v
    except ValueError:
        return None


def separar_tokens(frags):
    """Parte fragmentos de solo números como '3 3 3' en tokens con posición estimada."""
    salida = []
    for f in frags:
        partes = f["texto"].split()
        if len(partes) == 1 or not all(RE_NUMERO.match(p) for p in partes):
            salida.append(f)
            continue
        ancho = (f["x1"] - f["x0"]) / max(1, len(f["texto"]))
        pos = 0
        for p in partes:
            i = f["texto"].index(p, pos)
            salida.append({**f, "texto": p, "x0": f["x0"] + i * ancho,
                           "x1": f["x0"] + (i + len(p)) * ancho})
            pos = i + len(p)
    return salida


def mes_del_reporte(nombre_carpeta):
    m = re.search(r"(\d{4})-(\d{2})", nombre_carpeta)
    return f"{m.group(1)}-{m.group(2)}"


def region_del_cuadro(frags, numero):
    """Fragmentos entre el título 'Cuadro N° n' y la siguiente línea 'Fuente'."""
    titulo = next((f for f in frags if (m := RE_CUADRO.match(f["texto"])) and int(m.group(1)) == numero), None)
    if titulo is None:
        return None
    fuentes = [f for f in frags if f["texto"].startswith("Fuente") and f["y0"] > titulo["y1"]]
    fin = min((f["y0"] for f in fuentes), default=10**9)
    return [f for f in frags if titulo["y1"] < centro(f)[1] < fin]


def mejor_inclinacion(etiquetas, valores):
    """Pendiente (px de y por px de x) que mejor alinea valores con etiquetas."""
    mejor, error_min = 0.0, float("inf")
    for k in range(-30, 31):
        s = k / 1000
        filas = [centro(e)[1] - s * centro(e)[0] for e in etiquetas]
        error = sum(min(abs((centro(v)[1] - s * centro(v)[0]) - y) for y in filas) for v in valores)
        if error < error_min:
            mejor, error_min = s, error
    return mejor


def agrupar_columnas(xs, n):
    """Divide posiciones x en n columnas cortando en los n-1 huecos más grandes."""
    orden = sorted(set(round(x) for x in xs))
    huecos = sorted(range(1, len(orden)), key=lambda i: orden[i] - orden[i - 1], reverse=True)[: n - 1]
    cortes = sorted((orden[i - 1] + orden[i]) / 2 for i in huecos)
    return cortes


# ---------------------------------------------------------- cuadros con filas

def extraer_filas(region, n_columnas, numero):
    region = separar_tokens(region)
    # El encabezado termina donde aparece la etiqueta TOTAL de la primera columna
    # (la más a la izquierda; puede haber también una columna "Total").
    totales = [f for f in region if f["texto"].upper().startswith("TOTAL")]
    if not totales:
        return [], "no encontré la fila TOTAL"
    total = min(totales, key=lambda f: f["x0"])
    cuerpo = [f for f in region if centro(f)[1] > total["y0"] - 5]
    numeros = [f for f in cuerpo if RE_NUMERO.match(f["texto"]) and f["x0"] > total["x1"]]
    inicio_numeros = min(f["x0"] for f in numeros)
    etiquetas = [f for f in cuerpo if not RE_NUMERO.match(f["texto"]) and f["x0"] < inicio_numeros]
    # "TOTAL Caso: ..." llega a veces pegado en un fragmento: se separa.
    limpias = []
    for e in etiquetas:
        m = re.match(r"^(TOTAL)\s+(\S.*)$", e["texto"])
        if m:
            alto = e["y1"] - e["y0"]
            limpias.append({**e, "texto": "TOTAL", "y1": e["y0"] + alto / 2})
            limpias.append({**e, "texto": m.group(2), "y0": e["y0"] + alto / 2})
        else:
            limpias.append(e)
    etiquetas = sorted(limpias, key=lambda e: e["y0"])

    s = mejor_inclinacion(etiquetas, numeros)
    y_corr = lambda f: centro(f)[1] - s * centro(f)[0]

    if numero == 21:
        # Pocas celdas con datos: las columnas se ubican por el encabezado
        # (Total, Civiles, PNP/ de Muertos y luego de Heridos).
        cab = sorted((f for f in region if f["texto"].rstrip("/") in ("Total", "Civiles", "PNP")
                      and f["y1"] < total["y0"]), key=lambda f: centro(f)[0])
        if len(cab) != n_columnas:
            return [], f"encontré {len(cab)} de {n_columnas} columnas en el encabezado"
        xs = [centro(f)[0] for f in cab]
        columna = lambda f: min(range(n_columnas), key=lambda i: abs(xs[i] - centro(f)[0]))
    else:
        # Columnas: se fijan con los números de todas las filas.
        cortes = agrupar_columnas([centro(f)[0] for f in numeros], n_columnas)
        columna = lambda f: sum(centro(f)[0] > c for c in cortes)

    filas = [{"etiqueta": e["texto"], "y": y_corr(e), "valores": {}} for e in etiquetas]
    for f in numeros:
        fila = min(filas, key=lambda r: abs(r["y"] - y_corr(f)))
        fila["valores"][columna(f)] = a_numero(f["texto"])

    # Cuadro 21: los nombres de caso que ocupan dos renglones se juntan.
    if numero == 21:
        unidas = []
        for r in filas:
            continua = not re.match(r"^(TOTAL|CASO|Caso)", r["etiqueta"])
            if unidas and continua:
                unidas[-1]["etiqueta"] += " " + r["etiqueta"]
                unidas[-1]["valores"].update(r["valores"])
            else:
                unidas.append(r)
        filas = unidas

    return [[r["etiqueta"]] + [r["valores"].get(i, "") for i in range(n_columnas)] for r in filas], None


# --------------------------------------------------------- cuadros de serie

def extraer_serie(region, mes_reporte):
    region = separar_tokens(region)
    cab = [f for f in region if f["texto"] in MESES]
    if len(cab) < 13:
        return [], f"solo encontré {len(cab)} de 13 meses en el encabezado"
    cab.sort(key=lambda f: centro(f)[0])
    # Un valor está debajo del mes más cercano en x (comparar con ese mes, y no
    # con todo el encabezado, evita perder valores cuando la página está torcida).
    def debajo_del_encabezado(f):
        mes_cercano = min(cab, key=lambda c: abs(centro(c)[0] - centro(f)[0]))
        return centro(f)[1] > mes_cercano["y1"]
    valores = [f for f in region if RE_NUMERO.match(f["texto"]) and debajo_del_encabezado(f)
               and f["texto"] not in ("2024", "2025", "2026")]
    año, mes = map(int, mes_reporte.split("-"))
    periodos = []
    for k in range(12, -1, -1):  # 13 meses: del mismo mes del año anterior al actual
        a, m = año, mes - k
        while m < 1:
            a, m = a - 1, m + 12
        periodos.append(f"{a}-{m:02d}")
    # Verifica que el encabezado leído coincide con los meses esperados.
    esperado = [MESES[int(p[5:]) - 1] for p in periodos]
    if [f["texto"] for f in cab] != esperado:
        return [], f"encabezado inesperado: {[f['texto'] for f in cab]}"
    xs = [centro(f)[0] for f in cab]
    ancho = (xs[-1] - xs[0]) / 12
    celdas = {}
    for v in valores:
        i = min(range(13), key=lambda j: abs(xs[j] - centro(v)[0]))
        if abs(xs[i] - centro(v)[0]) < ancho / 2:
            celdas[i] = a_numero(v["texto"])
    return [[periodos[i], celdas.get(i, "")] for i in range(13)], None


# ------------------------------------------------------------------- main

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    reportes = sorted(p for p in CARPETA_OCR.iterdir() if p.is_dir())
    if not reportes:
        sys.exit(f"No hay OCR en {CARPETA_OCR}; corre antes scripts/ocr_pdfs.py")

    tablas = defaultdict(list)     # numero de cuadro -> filas con mes
    conteo = defaultdict(dict)     # numero -> {mes: filas}
    avisos = []

    for carpeta in reportes:
        mes = mes_del_reporte(carpeta.name)
        paginas = [json.loads(p.read_text(encoding="utf-8"))["fragmentos"]
                   for p in sorted(carpeta.glob("pagina-*.json"))]
        for numero in sorted({**CUADROS_FILAS, **CUADROS_SERIE}):
            region = next((r for frags in paginas if (r := region_del_cuadro(frags, numero))), None)
            if region is None:
                avisos.append(f"{mes} cuadro {numero}: no aparece en el escaneo")
                continue
            if numero in CUADROS_FILAS:
                filas, error = extraer_filas(region, len(CUADROS_FILAS[numero][2]), numero)
            else:
                filas, error = extraer_serie(region, mes)
            if error:
                avisos.append(f"{mes} cuadro {numero}: {error}")
                continue
            tablas[numero] += [[mes] + f for f in filas]
            conteo[numero][mes] = len(filas)
            vacias = sum(1 for f in filas for v in f[1:] if v == "")
            if vacias:
                avisos.append(f"{mes} cuadro {numero}: {vacias} celda(s) vacía(s) (sin dato o no leída por el OCR)")
            # Control: las filas deben sumar el TOTAL en cada columna de conteo.
            if numero in CUADROS_FILAS and filas[0][0].upper() == "TOTAL":
                nombres = CUADROS_FILAS[numero][2]
                for i, nombre in enumerate(nombres, start=1):
                    if nombre == "porcentaje":
                        continue
                    suma = sum(f[i] for f in filas[1:] if isinstance(f[i], (int, float)))
                    tot = filas[0][i]
                    if isinstance(tot, (int, float)) and suma != tot:
                        avisos.append(f"{mes} cuadro {numero}: columna {nombre} suma {suma} pero TOTAL dice {tot}")

    meses = [mes_del_reporte(c.name) for c in reportes]
    print("Filas por CSV y mes\n")
    print(f"{'archivo':44}" + "".join(f"{m:>9}" for m in meses))
    for numero in sorted(tablas):
        if numero in CUADROS_FILAS:
            nombre, etiqueta, columnas = CUADROS_FILAS[numero]
            encabezado = ["mes", etiqueta] + columnas
        else:
            nombre, variable = CUADROS_SERIE[numero]
            encabezado = ["mes", "periodo", variable]
        ruta = CARPETA_SALIDA / f"{nombre}.csv"
        with ruta.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(encabezado)
            w.writerows(tablas[numero])
        print(f"{nombre + '.csv':44}" + "".join(f"{conteo[numero].get(m, '—'):>9}" for m in meses))

    if avisos:
        print("\nAvisos:")
        for a in avisos:
            print("  -", a)


if __name__ == "__main__":
    main()

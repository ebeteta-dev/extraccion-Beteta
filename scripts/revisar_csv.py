"""
Revisa los CSV de cuadros en datos/ sin modificarlos. Para cada mes comprueba:

  1. Sumas: que las filas sumen el TOTAL (cada columna de conteo y los
     porcentajes) y, dentro de cada fila, que el total sea la suma de sus partes
     (activo + latente, civiles + PNP/FFAA, autoridades competentes).
     En las series mensuales (cuadros 8, 22, 23) compara los meses que se
     repiten entre un reporte y el siguiente.
  2. Categorías: que cada mes tenga todas las filas que aparecen en algún mes
     (no aplica al cuadro 21, cuyos casos cambian cada mes).
  3. Nombres: que una misma categoría se escriba igual en todos los meses
     (detecta variantes de tildes, mayúsculas o espacios).

También lista las celdas vacías (sin dato o no leídas por el OCR) y los
cuadros que faltan. Cada observación indica PDF y página.

Uso:  .venv\\Scripts\\python scripts\\revisar_csv.py
"""

import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
OCR = DATOS / "ocr"
RE_CUADRO = re.compile(r"^Cuadro\s*N\.?\s*°?\s*(\d+)")

# Columnas que deben sumar el total dentro de cada fila.
PARTES_DE_FILA = {
    3: ("total", ["activo", "latente"]),
    7: ("total", ["gobierno_nacional", "gobierno_regional", "gobierno_local", "poder_judicial",
                  "org_constitucional_autonomo", "poder_legislativo"]),
    21: [("muertos_total", ["muertos_civiles", "muertos_pnp_ffaa"]),
         ("heridos_total", ["heridos_civiles", "heridos_pnp_ffaa"])],
}


def numero(v):
    if v in ("", None):
        return None
    return float(v)


def normalizar(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t.lower())


def ubicar_paginas():
    """{(mes, cuadro): 'reporte-...pdf p.N'} a partir del OCR."""
    lugar = {}
    for carpeta in sorted(p for p in OCR.iterdir() if p.is_dir()):
        mes = re.search(r"(\d{4}-\d{2})", carpeta.name).group(1)
        for pag in sorted(carpeta.glob("pagina-*.json")):
            for f in json.loads(pag.read_text(encoding="utf-8"))["fragmentos"]:
                if m := RE_CUADRO.match(f["texto"]):
                    lugar[(mes, int(m.group(1)))] = f"{carpeta.name}.pdf p.{int(pag.stem[-2:])}"
    return lugar


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    lugar = ubicar_paginas()
    meses = sorted({k[0] for k in lugar} | {re.search(r"(\d{4}-\d{2})", p.name).group(1)
                                           for p in OCR.iterdir() if p.is_dir()})
    obs = defaultdict(list)   # tipo -> lista de textos
    donde = lambda mes, c: lugar.get((mes, c), f"reporte {mes} (cuadro no encontrado)")

    for ruta in sorted(DATOS.glob("cuadro*.csv")):
        c = int(ruta.name[6:8])
        filas = list(csv.DictReader(ruta.open(encoding="utf-8")))
        columnas = list(filas[0].keys())
        por_mes = defaultdict(list)
        for f in filas:
            por_mes[f["mes"]].append(f)

        for mes in meses:
            if mes not in por_mes:
                obs["Cuadros que faltan"].append(f"Cuadro {c}, {mes}: no está en el PDF escaneado "
                                                 f"(reporte {mes})")

        # ---- celdas vacías
        for mes, fs in por_mes.items():
            for f in fs:
                vacias = [k for k in columnas[2:] if f[k] == ""]
                if vacias:
                    etiqueta = f[columnas[1]]
                    obs["Celdas vacías"].append(
                        f"Cuadro {c}, {mes}, fila '{etiqueta}': {', '.join(vacias)} — {donde(mes, c)}")

        es_serie = columnas[1] == "periodo"
        if es_serie:
            # ---- coherencia entre reportes para los meses que se repiten
            valores = defaultdict(dict)
            for f in filas:
                valores[f["periodo"]][f["mes"]] = f[columnas[2]]
            for periodo, vs in sorted(valores.items()):
                leidos = {m: v for m, v in vs.items() if v != ""}
                if len(set(leidos.values())) > 1:
                    detalle = "; ".join(f"reporte {m}: {v} ({donde(m, c)})" for m, v in sorted(leidos.items()))
                    obs["Sumas y totales"].append(f"Cuadro {c}, periodo {periodo} cambia entre reportes — {detalle}")
            continue

        etiqueta_col = columnas[1]
        conteos = [k for k in columnas[2:] if k != "porcentaje"]

        for mes, fs in por_mes.items():
            total = next((f for f in fs if f[etiqueta_col].upper() == "TOTAL"), None)
            resto = [f for f in fs if f is not total]
            if total is None:
                obs["Sumas y totales"].append(f"Cuadro {c}, {mes}: no hay fila TOTAL — {donde(mes, c)}")
                continue
            # ---- suma de filas = TOTAL
            for k in columnas[2:]:
                t = numero(total[k])
                vals = [numero(f[k]) for f in resto]
                if t is None:
                    continue
                suma = sum(v for v in vals if v is not None)
                tolerancia = 0.25 if k == "porcentaje" else 0
                if abs(suma - t) > tolerancia:
                    nota = " (hay celdas vacías)" if None in vals else ""
                    fmt = (lambda x: f"{x:.1f}%") if k == "porcentaje" else (lambda x: f"{x:g}")
                    obs["Sumas y totales"].append(
                        f"Cuadro {c}, {mes}, columna {k}: las filas suman {fmt(suma)} y el TOTAL dice "
                        f"{fmt(t)}{nota} — {donde(mes, c)}")
            # ---- porcentaje coherente con el conteo
            if "porcentaje" in columnas:
                base = conteos[0]
                t = numero(total[base])
                for f in resto:
                    v, p = numero(f[base]), numero(f["porcentaje"])
                    if None not in (v, p, t) and t and abs(v / t * 100 - p) > 0.15:
                        obs["Sumas y totales"].append(
                            f"Cuadro {c}, {mes}, fila '{f[etiqueta_col]}': {v:g} de {t:g} es "
                            f"{v / t * 100:.1f}%, pero el cuadro dice {p:g}% — {donde(mes, c)}")
            # ---- total de cada fila = suma de sus partes
            reglas = PARTES_DE_FILA.get(c, [])
            reglas = [reglas] if isinstance(reglas, tuple) else reglas
            for col_total, partes in reglas:
                for f in fs:
                    t = numero(f[col_total])
                    vals = [numero(f[p]) for p in partes]
                    if t is None and all(v is None for v in vals):
                        continue
                    suma = sum(v for v in vals if v is not None)
                    if (t or 0) != suma:
                        nota = " (hay celdas vacías)" if None in vals or t is None else ""
                        obs["Sumas y totales"].append(
                            f"Cuadro {c}, {mes}, fila '{f[etiqueta_col]}': {col_total} = "
                            f"{'vacío' if t is None else f'{t:g}'} pero {' + '.join(partes)} = {suma:g}"
                            f"{nota} — {donde(mes, c)}")

        if c == 21:
            continue  # los casos cambian de mes a mes
        # ---- nombres: variantes de escritura de la misma categoría
        variantes = defaultdict(lambda: defaultdict(list))
        for f in filas:
            variantes[normalizar(f[etiqueta_col])][f[etiqueta_col]].append(f["mes"])
        for clave, formas in variantes.items():
            if len(formas) > 1:
                detalle = "; ".join(f"'{forma}' en {', '.join(ms)} ({', '.join(donde(m, c) for m in ms)})"
                                    for forma, ms in formas.items())
                obs["Nombres escritos distinto"].append(f"Cuadro {c}: {detalle}")
        # ---- categorías que faltan (comparando la forma normalizada)
        todas = {clave: next(iter(formas)) for clave, formas in variantes.items()}
        for mes, fs in sorted(por_mes.items()):
            presentes = {normalizar(f[etiqueta_col]) for f in fs}
            for clave in sorted(set(todas) - presentes):
                obs["Categorías que faltan"].append(
                    f"Cuadro {c}, {mes}: falta '{todas[clave]}' — {donde(mes, c)}")
            repetidas = [f[etiqueta_col] for f in fs
                         if [normalizar(g[etiqueta_col]) for g in fs].count(normalizar(f[etiqueta_col])) > 1]
            if repetidas:
                obs["Categorías que faltan"].append(
                    f"Cuadro {c}, {mes}: fila repetida {sorted(set(repetidas))} — {donde(mes, c)}")

    # ---- consistencia entre cuadros del mismo reporte
    def leer(nombre):
        return list(csv.DictReader((DATOS / nombre).open(encoding="utf-8")))
    try:
        c3, c7, c15, c17 = (leer(n) for n in ("cuadro03_conflictos_por_region.csv",
                                              "cuadro07_autoridad_competente_por_tipo.csv",
                                              "cuadro15_conflictos_por_tipo.csv",
                                              "cuadro17_socioambientales_por_actividad.csv"))
        for mes in meses:
            tot = lambda tabla, col, fila="TOTAL", etq=None: next(
                (f[col] for f in tabla if f["mes"] == mes and f[etq or list(f)[1]] == fila), "")
            totales = {"cuadro 3": tot(c3, "total"), "cuadro 7": tot(c7, "total"), "cuadro 15": tot(c15, "casos")}
            if len(set(totales.values())) > 1:
                obs["Entre cuadros del mismo reporte"].append(
                    f"{mes}: el TOTAL de conflictos no coincide — "
                    + ", ".join(f"{k}: {v}" for k, v in totales.items()))
            for etiqueta in {f["tipo"] for f in c15 if f["mes"] == mes} - {"TOTAL"}:
                a, b = tot(c15, "casos", etiqueta), tot(c7, "total", etiqueta)
                if a != b:
                    obs["Entre cuadros del mismo reporte"].append(
                        f"{mes}, tipo '{etiqueta}': cuadro 15 dice {a} y cuadro 7 dice {b} — "
                        f"{donde(mes, 15)}; {donde(mes, 7)}")
            s15, s17 = tot(c15, "casos", "Socioambiental"), tot(c17, "casos")
            if s15 != s17:
                obs["Entre cuadros del mismo reporte"].append(
                    f"{mes}: socioambientales en cuadro 15 = {s15}, pero TOTAL del cuadro 17 = {s17} — "
                    f"{donde(mes, 15)}; {donde(mes, 17)}")
    except (FileNotFoundError, StopIteration):
        pass

    orden = ["Sumas y totales", "Categorías que faltan", "Nombres escritos distinto",
             "Entre cuadros del mismo reporte", "Cuadros que faltan", "Celdas vacías"]
    for tipo in orden:
        print(f"\n## {tipo} ({len(obs[tipo])})")
        for o in obs[tipo] or ["(nada)"]:
            print("  -", o)


if __name__ == "__main__":
    main()

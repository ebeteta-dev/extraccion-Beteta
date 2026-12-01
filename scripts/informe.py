"""
Genera informe/informe.docx (dos páginas) a partir de los CSV de datos/.

Uso:  .venv\\Scripts\\python scripts\\informe.py
"""

import csv
from collections import defaultdict
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SALIDA = RAIZ / "informe" / "informe.docx"
MESES = {"2025-08": "Ago 2025", "2025-09": "Set 2025", "2025-10": "Oct 2025"}
GRIS = RGBColor(0x59, 0x59, 0x59)


def leer(nombre):
    return list(csv.DictReader((DATOS / nombre).open(encoding="utf-8")))


def sombrear(celda, color):
    tc = celda._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), color)
    tc.append(sh)


def tabla(doc, encabezado, filas, anchos, negrita_primera=False):
    t = doc.add_table(rows=1, cols=len(encabezado))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = "Table Grid"
    for i, texto in enumerate(encabezado):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(texto)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        sombrear(c, "3A5A78")
    for k, fila in enumerate(filas):
        celdas = t.add_row().cells
        for i, texto in enumerate(fila):
            celdas[i].text = ""
            p = celdas[i].paragraphs[0]
            r = p.add_run(str(texto))
            r.font.size = Pt(9.5)
            if negrita_primera and k == 0:
                r.bold = True
            if i > 0:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for fila in t.rows:
        for i, ancho in enumerate(anchos):
            fila.cells[i].width = Cm(ancho)
        for c in fila.cells:
            c.paragraphs[0].paragraph_format.space_after = Pt(0)
    return t


def nota(doc, texto):
    p = doc.add_paragraph()
    r = p.add_run(texto)
    r.font.size = Pt(8.5)
    r.italic = True
    r.font.color.rgb = GRIS
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(6)


def vineta(doc, negrita, texto):
    p = doc.add_paragraph(style="List Bullet")
    if negrita:
        p.add_run(negrita).bold = True
    p.add_run(texto)
    p.paragraph_format.space_after = Pt(2)


def main():
    c15 = leer("cuadro15_conflictos_por_tipo.csv")
    c3 = leer("cuadro03_conflictos_por_region.csv")
    c8 = leer("cuadro08_conflictos_nuevos_por_mes.csv")
    radios = leer("radios.csv")

    # Tabla Defensoría: cuadro 15 (tipo × mes) + activos y Huancavelica del cuadro 3.
    por_tipo = defaultdict(dict)
    orden = []
    for f in c15:
        if f["tipo"] not in orden:
            orden.append(f["tipo"])
        por_tipo[f["tipo"]][f["mes"]] = f["casos"]
    meses = list(MESES)
    filas_def = [[t] + [por_tipo[t].get(m) or "s. d.*" for m in meses] for t in orden]
    reg = {(f["mes"], f["region"]): f for f in c3}
    filas_def.append(["Activos (de los cuales)"] + [reg[(m, "TOTAL")]["activo"] for m in meses])
    filas_def.append(["En Huancavelica"] + [reg[(m, "Huancavelica")]["total"] for m in meses])
    nuevos = {f["mes"]: f["conflictos_nuevos"] for f in c8 if f["mes"] == f["periodo"]}
    filas_def.append(["Conflictos nuevos en el mes"] + [nuevos[m] for m in meses])

    # Tabla radios: segundos por tipo.
    def seg(mmss):
        m, s = map(int, mmss.split(":"))
        return m * 60 + s
    tiempo = defaultdict(lambda: defaultdict(int))
    for f in radios:
        tiempo[(f["radio"], f["provincia"])][f["tipo"]] += seg(f["minuto_fin"]) - seg(f["minuto"])
    fmt = lambda s: f"{s // 60}:{s % 60:02d}" if s else "—"
    filas_rad = [[f"{r} ({p})", fmt(t["noticia"]), fmt(t["anuncio"]), fmt(t["publicidad"]),
                  fmt(t["música"]), fmt(t["ruido"])] for (r, p), t in tiempo.items()]

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    for lado in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, lado, Cm(2.2))
    base = doc.styles["Normal"]
    base.font.name = "Calibri"
    base.font.size = Pt(11)
    base.paragraph_format.space_after = Pt(4)
    base.paragraph_format.line_spacing = 1.08
    for nivel, tam in (("Title", 17), ("Heading 1", 12.5)):
        s = doc.styles[nivel]
        s.font.name = "Calibri"
        s.font.size = Pt(tam)
        s.font.bold = True
        s.font.color.rgb = RGBColor(0x1F, 0x3A, 0x55)
        s.paragraph_format.space_before = Pt(8 if nivel != "Title" else 0)
        s.paragraph_format.space_after = Pt(3)
        s.paragraph_format.keep_with_next = True

    doc.add_paragraph("Conflictos sociales y radio local en Huancavelica", style="Title")
    p = doc.add_paragraph()
    r = p.add_run("Extracción de datos de reportes escaneados de la Defensoría del Pueblo y de "
                  "grabaciones de radio · Edmundo Beteta · 30 de noviembre de 2026")
    r.font.size = Pt(9.5)
    r.font.color.rgb = GRIS

    doc.add_heading("Pregunta", level=1)
    doc.add_paragraph(
        "¿Cómo cambiaron los conflictos sociales registrados por la Defensoría del Pueblo entre agosto "
        "y octubre de 2025, y aparecen esos temas en la programación de radios locales de Huancavelica?")

    doc.add_heading("Fuentes y cómo se extrajeron", level=1)
    vineta(doc, "Defensoría del Pueblo. ",
           "Reportes mensuales de conflictos sociales N.° 258, 259 y 260 (agosto a octubre de 2025), 3 de los "
           "10 disponibles, en PDF escaneado de 5 páginas cada uno. Se leyeron con PaddleOCR (modelos mobile, "
           "en CPU y en paralelo) y cada cuadro se reconstruyó según la posición de cada número en la página, "
           "para no perder celdas vacías. Resultan 8 CSV, uno por cuadro repetido, con la columna “mes”.")
    vineta(doc, "Radios. ",
           "Del catálogo de 348 radios se eligieron dos de Huancavelica que respondieron en la prueba del "
           "30 de noviembre: Radio Condor (provincia de Huancavelica) y Radio Universo 88.3 FM (Tayacaja). "
           "Se grabaron a la vez 5 minutos de cada una (21:21 h), se transcribieron con Whisper (faster-whisper, "
           "modelo small) y cada tramo se clasificó a mano en datos/radios.csv como noticia, anuncio, "
           "publicidad, música o ruido, con la cita literal.")

    doc.add_heading("Defensoría: conflictos por tipo", level=1)
    tabla(doc, ["Tipo de conflicto"] + list(MESES.values()), filas_def, [7.6, 2.6, 2.6, 2.6],
          negrita_primera=True)
    nota(doc, "Fuente: Defensoría del Pueblo, cuadros 15, 3 y 8 de cada reporte (número de casos). "
              "* La celda no fue leída por el OCR; el PDF dice 0.")

    doc.add_heading("Radios: qué se emitió en 5 minutos", level=1)
    tabla(doc, ["Radio (provincia)", "Noticias", "Anuncios", "Publicidad", "Música", "Ruido"],
          filas_rad, [6.0, 2.0, 2.0, 2.2, 2.0, 1.6])
    nota(doc, "Duración en minutos:segundos, según datos/radios.csv. La publicidad de Radio Universo son "
              "cuñas de la propia emisora; la de Radio Condor, un anuncio de una productora de spots.")

    act = [int(reg[(m, "TOTAL")]["activo"]) for m in meses]
    lat = [int(reg[(m, "TOTAL")]["latente"]) for m in meses]
    tot = [int(reg[(m, "TOTAL")]["total"]) for m in meses]
    doc.add_heading("Hallazgo", level=1)
    doc.add_paragraph(
        f"El número total de conflictos casi no varió ({tot[0]} a {tot[-1]}), pero los conflictos activos "
        f"pasaron de {act[0]} a {act[-1]} (+{act[-1] - act[0]}) mientras los latentes bajaron de {lat[0]} a "
        f"{lat[-1]}: en tres meses, conflictos que estaban en pausa volvieron a manifestarse. Los "
        "socioambientales siguen siendo la mitad del total y, dentro de ellos, la minería explica alrededor "
        "del 61 %. Huancavelica registra entre 2 y 3 conflictos, todos activos; sin embargo, en los 10 minutos "
        "grabados de sus radios no hubo ninguna noticia ni anuncio sobre ellos: solo música y publicidad.")

    doc.add_heading("Limitaciones", level=1)
    vineta(doc, "Muestra pequeña. ",
           "Se procesaron 3 de los 10 reportes y 5 minutos por radio a las 21 h, un horario musical; no "
           "permite concluir que estas radios no informan sobre conflictos.")
    vineta(doc, "Errores del propio reporte, que se dejaron como están. ",
           "En el cuadro 17 de agosto (N.° 258, p. 4) las actividades suman 100, pero el total dice 98, y los "
           "porcentajes no corresponden a los casos. Los heridos de setiembre de 2025 figuran como 1 en el "
           "reporte de setiembre y como 0 en el de octubre (cuadro 22, p. 5). El título del cuadro 21 de "
           "agosto dice “julio 2025”.")
    vineta(doc, "Errores del OCR detectados en la revisión. ",
           "“San Martín” se leyó sin tilde en agosto y octubre; quedaron vacías celdas con 0 o “-” (Electoral "
           "en octubre, varios meses de los cuadros 22, 23 y 21), sobre todo las de fondo oscuro. El cuadro "
           "23 de octubre no está en el escaneo.")
    vineta(doc, "Errores corregidos en la extracción. ",
           "Al construir los CSV se corrigieron fallos del procedimiento, no de los datos: números asignados "
           "a columnas equivocadas en el cuadro 21 y valores perdidos por la inclinación de las páginas en las "
           "series mensuales. Los valores leídos no se modificaron a mano.")
    vineta(doc, "Transcripción. ",
           "Whisper inventa frases sobre la música (p. ej. “Subtítulos realizados por la comunidad de "
           "Amara.org”) y deforma nombres (“radio diverso” por “radio Universo”); la clasificación de tramos "
           "fue manual.")

    SALIDA.parent.mkdir(exist_ok=True)
    doc.save(SALIDA)
    print(f"Guardado {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()

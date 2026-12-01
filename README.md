# extraccion-Beteta

Extracción de datos de dos fuentes difíciles de leer por máquina, para responder:

> ¿Cómo cambiaron los conflictos sociales registrados por la Defensoría del Pueblo entre agosto y
> octubre de 2025, y aparecen esos temas en la programación de radios locales de Huancavelica?

El resultado es el informe de dos páginas [`informe/informe.docx`](informe/informe.docx).

## Qué se hizo

1. **OCR de reportes escaneados.** Se leyeron con PaddleOCR los reportes mensuales de conflictos
   sociales N.° 258, 259 y 260 (agosto, setiembre y octubre de 2025). Son PDFs de 5 páginas cada
   uno, convertidos en imagen. El texto de cada página quedó en `datos/ocr/`.
2. **Cuadros a CSV.** Cada cuadro que se repite en los tres meses se reconstruyó a partir de la
   posición de cada número en la página. Así no se pierden las celdas vacías y se corrige la
   inclinación del escaneo. Quedó un CSV por cuadro en `datos/cuadroNN_*.csv`, con la columna
   `mes`.
3. **Revisión.** Se comprobó que las filas sumen el TOTAL, que estén todas las categorías y que los
   nombres se escriban igual en todos los meses. Los errores encontrados **no se corrigieron** en los
   CSV: están listados en la sección de limitaciones del informe.
4. **Grabación de radios.** Del catálogo de radios se eligieron dos de Huancavelica que respondieron
   en la prueba del 30/11: Radio Condor (provincia de Huancavelica) y Radio Universo 88.3 FM
   (Tayacaja). Se grabaron 5 minutos de las dos a la vez el 30/11/2026, a las 21:21.
5. **Transcripción.** Los audios se transcribieron con Whisper (faster-whisper, modelo `small`) y
   quedaron en `datos/transcripciones/`. Cada tramo se clasificó a mano en
   [`datos/radios.csv`](datos/radios.csv) como noticia, anuncio, publicidad, música o ruido, con la
   cita literal. En esos 5 minutos no hubo noticias: solo música y publicidad.
6. **Informe.** `scripts/informe.py` arma el Word con los CSV.

## De dónde vienen los datos

| Datos | Fuente |
|---|---|
| `insumos-clase2/pdfs-escaneados/` | Reportes mensuales de conflictos sociales de la [Defensoría del Pueblo del Perú](https://www.defensoria.gob.pe/categorias_de_documentos/reportes/), agosto 2025 a julio 2026 (10 reportes; aquí se procesaron los 3 primeros). **No están en el repositorio** (ver abajo). |
| `insumos-clase2/radios.csv` | Catálogo de 348 radios del Perú con la dirección de su señal en vivo. Viene del proyecto [Tremor](https://github.com/nicosil02/tremor) de Nicolás Silva Andújar (licencia MIT). |
| `audio/` | Grabaciones propias de las señales en vivo. **No están en el repositorio.** |

Los PDFs, los audios y el entorno de Python están excluidos en `.gitignore` por su tamaño. Lo que sí
está en el repositorio (texto del OCR, transcripciones y CSV) basta para revisar los resultados y
volver a generar los CSV y el informe.

## Estructura

```
insumos-clase2/   datos de partida (LEEME.md, radios.csv; los PDFs no se suben)
scripts/          programas, en el orden en que se usan:
  ocr_pdfs.py           PDFs escaneados -> datos/ocr/
  extraer_cuadros.py    datos/ocr/ -> datos/cuadroNN_*.csv
  revisar_csv.py        revisa los CSV (no modifica nada)
  grabar_radios.py      graba radios en vivo -> audio/
  transcribir_audios.py audio/ -> datos/transcripciones/
  informe.py            datos/*.csv -> informe/informe.docx
datos/            resultados intermedios y finales
informe/          informe en Word
```

## Cómo repetirlo

Probado en Windows 11 con Python 3.11.9, en CPU (Intel i3-N300, 8 GB de RAM).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Copia los PDFs de los reportes en `insumos-clase2/pdfs-escaneados/` y luego:

```powershell
# 1. OCR (unos 3 minutos por reporte; con --pdf se procesan solo los que contengan ese texto)
.venv\Scripts\python scripts\ocr_pdfs.py --pdf reporte-258
.venv\Scripts\python scripts\ocr_pdfs.py --pdf reporte-259
.venv\Scripts\python scripts\ocr_pdfs.py --pdf reporte-260

# 2. Cuadros a CSV y revisión
.venv\Scripts\python scripts\extraer_cuadros.py
.venv\Scripts\python scripts\revisar_csv.py

# 3. Radios: grabar 5 minutos y transcribir
.venv\Scripts\python scripts\grabar_radios.py --radio "Radio Condor" --radio "Radio Universo 88.3 FM"
.venv\Scripts\python scripts\transcribir_audios.py
.venv\Scripts\python scripts\transcribir_audios.py --sin-vad

# 4. Informe
.venv\Scripts\python scripts\informe.py
```

Notas:

- **Una grabación nueva será distinta.** Las radios transmiten en vivo, así que `datos/radios.csv`
  (clasificado a mano) solo corresponde a la grabación del 30/11/2026.
- **Modelos de PaddleOCR.** El OCR usa los modelos *mobile*, unas 5 veces más rápidos en CPU. Con
  `--modelo medium` se usan los grandes. La aceleración oneDNN está desactivada porque falla con
  Paddle 3.3 en Windows.
- **Primer uso.** La primera vez se descargan los modelos de PaddleOCR (~130 MB) y de Whisper
  (~480 MB para `small`).
- **Whisper y PaddleOCR en un mismo script.** Hay que importar `faster_whisper` antes que `paddle`;
  en el orden inverso, Whisper falla por un conflicto de DLL.

## Limitaciones principales

- Se procesaron 3 de los 10 reportes y 5 minutos por radio, en horario nocturno y musical.
- Los reportes de la Defensoría tienen errores propios. Por ejemplo, en el cuadro 17 de agosto las
  actividades suman 100, pero el TOTAL dice 98.
- El OCR dejó algunas celdas vacías (sobre todo las de fondo oscuro) y omitió tildes.

`scripts/revisar_csv.py` muestra la lista completa, con PDF y página.

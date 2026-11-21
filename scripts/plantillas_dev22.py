"""Plantillas de DEV22 para el PO: inventario de videos y aforos con el formato que lee la herramienta.

Uso: python plantillas_dev22.py <raíz del proyecto>
Escribe docs/plantillas/dev22/inventario_videos.xlsx y aforos_frutales.xlsx (no sobrescribe).
"""

import json
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

ROOT = Path(sys.argv[1]).resolve()
OUT = ROOT / "docs" / "plantillas" / "dev22"
CASE = json.loads((ROOT / "datos/casos/caso-001/case.json").read_text(encoding="utf-8"))

FONT = "Arial"
GREEN_COLUMN = 6
"""Columna que se calcula sola: la duración del video y el verde en segundos."""
HEAD = Font(name=FONT, bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")  # amarillo claro: lo que se llena
FIXED_FILL = PatternFill("solid", fgColor="E7E6E6")  # gris: ya viene puesto, no se cambia
EXAMPLE_FONT = Font(name=FONT, italic=True, color="7F7F7F")
BODY = Font(name=FONT)
BOLD = Font(name=FONT, bold=True)
TITLE = Font(name=FONT, bold=True, size=14)
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

ACCESSES = {
    "279893869#6": "Javier Prado, de este a oeste",
    "1183810724#2": "Javier Prado, de oeste a este",
    "282567283#5": "Los Frutales, de norte a sur",
    "88161175#3": "Los Frutales, de sur a norte",
    "1436359637#0": "Entrada menor (1436359637#0)",
    "1185174556": "Entrada menor (1185174556)",
    "563085958": "Entrada menor (563085958)",
}
EXITS = {
    "1290849747#3": "Javier Prado, hacia el oeste",
    "282567279#1": "Javier Prado, hacia el este",
    "282567282#2": "Los Frutales, hacia el norte",
    "88160954#4": "Los Frutales, hacia el sur",
}
TURNS = {  # (acceso, salida) -> giro
    ("279893869#6", "282567282#2"): "derecha",
    ("279893869#6", "1290849747#3"): "de frente",
    ("88161175#3", "282567279#1"): "derecha",
    ("88161175#3", "282567282#2"): "de frente",
    ("88161175#3", "1290849747#3"): "izquierda",
    ("1183810724#2", "88160954#4"): "derecha",
    ("1183810724#2", "282567279#1"): "de frente",
    ("1183810724#2", "282567282#2"): "izquierda",
    ("282567283#5", "1290849747#3"): "derecha",
    ("282567283#5", "88160954#4"): "de frente",
    ("282567283#5", "282567279#1"): "izquierda",
}
CLASSES = [
    ("passenger", "Auto", "Autos, taxis, camionetas y SUV"),
    ("motorcycle", "Moto", "Motos y mototaxis (por confirmar: ver la hoja «Clases»)"),
    ("bus", "Bus", "Buses, microbuses, combis y coasters (por confirmar)"),
    ("truck", "Camión", "Camiones y vehículos de carga"),
]
HEADER = [
    "case_id",
    "observation_id",
    "source_id",
    "origin",
    "start",
    "end",
    "movement_id",
    "vehicle_class",
    "count",
    "quality_state",
]


def movements() -> list[dict[str, str]]:
    rows = []
    for m in CASE["movements"]:
        lane = m["incoming_lanes"][0]
        index = int(lane.rsplit("_", 1)[1])
        exit_edge = m["outgoing_edges"][0]
        rows.append(
            {
                "id": m["id"],
                "acceso": ACCESSES[m["approach_id"]],
                "carril": f"{index + 1}",
                "salida": EXITS[exit_edge],
                "giro": TURNS.get((m["approach_id"], exit_edge), "—"),
                "lane": lane,
            }
        )
    return rows


def header(ws: Worksheet, row: int, names: list[str], widths: list[int] | None = None) -> None:
    for col, name in enumerate(names, start=1):
        cell = ws.cell(row=row, column=col, value=name)
        cell.font, cell.fill, cell.border = HEAD, HEAD_FILL, BOX
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    if widths:
        for col, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def text_block(ws: Worksheet, lines: list[tuple[str, Font]], width: int = 110) -> None:
    ws.column_dimensions["A"].width = width
    for row, (text, font) in enumerate(lines, start=1):
        cell = ws.cell(row=row, column=1, value=text)
        cell.font, cell.alignment = font, WRAP


def inventory() -> Workbook:
    wb = Workbook()
    ins = wb.active
    ins.title = "Instrucciones"
    text_block(
        ins,
        [
            ("Inventario de videos del cruce Javier Prado con Los Frutales (DEV22, D2)", TITLE),
            ("", BODY),
            (
                "Para qué sirve: saber qué videos hay, qué día y hora cubren y qué se ve en cada uno, "
                "para planificar el conteo y separar los días de ajuste y de comprobación de SUMO.",
                BODY,
            ),
            ("", BODY),
            (
                "Privacidad: aquí solo va el NOMBRE del archivo, nunca el video ni una captura. Los "
                "videos se quedan en tu disco. La herramienta calculará su huella (SHA-256) leyendo el "
                "archivo, sin abrir ninguna imagen.",
                BOLD,
            ),
            ("", BODY),
            ("Cómo llenarla:", BOLD),
            (
                "1. Una fila por video, en la hoja «Videos». Las celdas amarillas son las que llenas.",
                BODY,
            ),
            (
                "2. La fila gris en cursiva es un EJEMPLO de formato: bórrala o escribe encima.",
                BODY,
            ),
            (
                "3. video_id: un código corto y único que inventas tú (V01, V02…). Es el que irá en "
                "la columna source_id de los aforos, para saber de qué video salió cada conteo.",
                BODY,
            ),
            (
                "4. Fecha en formato AAAA-MM-DD y horas en hh:mm:ss, en la hora de Lima (-05:00). "
                "La hora es la del tráfico grabado, no la de cuando procesaste el video.",
                BODY,
            ),
            (
                "5. En cada acceso escribe «sí» si se ve completo, «parcial» si se ve una parte o «no».",
                BODY,
            ),
            (
                "6. «Semáforo visible»: si en el video se ve cuándo cambia la luz (sirve para medir "
                "el plan vigente). Hace falta ver al menos un ciclo completo (unos 3 a 4 minutos).",
                BODY,
            ),
            ("7. La duración se calcula sola.", BODY),
        ],
    )
    ws = wb.create_sheet("Videos")
    names = [
        "video_id",
        "archivo (solo el nombre)",
        "fecha (AAAA-MM-DD)",
        "hora_inicio (hh:mm:ss)",
        "hora_fin (hh:mm:ss)",
        "duración (min)",
        "medio (dron, cámara fija…)",
        "ubicación o altura",
        "Javier Prado de este a oeste",
        "Javier Prado de oeste a este",
        "Los Frutales de norte a sur",
        "Los Frutales de sur a norte",
        "entradas menores",
        "semáforo visible",
        "calidad de imagen",
        "software de conteo",
        "notas",
    ]
    header(ws, 1, names, [10, 30, 14, 14, 14, 11, 16, 18, 14, 14, 14, 14, 12, 12, 14, 18, 40])
    example = [
        "V01",
        "ejemplo_dron_01.mp4",
        "2026-11-05",
        "07:45:00",
        "08:00:00",
        None,
        "dron",
        "unos 100 m de altura",
        "sí",
        "sí",
        "parcial",
        "sí",
        "no",
        "sí",
        "buena",
        "(nombre del programa)",
        "EJEMPLO: borrar esta fila",
    ]
    yes = DataValidation(type="list", formula1='"sí,parcial,no"', allow_blank=True)
    seen = DataValidation(type="list", formula1='"sí,no"', allow_blank=True)
    quality = DataValidation(type="list", formula1='"buena,regular,mala"', allow_blank=True)
    for dv in (yes, seen, quality):
        ws.add_data_validation(dv)
    for row in range(2, 52):
        for col in range(1, len(names) + 1):
            cell = ws.cell(row=row, column=col)
            cell.border, cell.font = BOX, BODY
            if col != GREEN_COLUMN:  # la duración, que también va en la sexta columna
                cell.fill = INPUT_FILL
                cell.number_format = "@"
        ws.cell(
            row=row, column=6
        ).value = (
            f'=IF(OR(D{row}="",E{row}=""),"",ROUND((TIMEVALUE(E{row})-TIMEVALUE(D{row}))*1440,1))'
        )
        ws.cell(row=row, column=6).number_format = "0.0"
        ws.cell(row=row, column=6).fill = FIXED_FILL
        for col in (9, 10, 11, 12, 13):
            yes.add(ws.cell(row=row, column=col))
        seen.add(ws.cell(row=row, column=14))
        quality.add(ws.cell(row=row, column=15))
    for col, value in enumerate(example, start=1):
        if value is not None:
            cell = ws.cell(row=2, column=col, value=value)
            cell.font = EXAMPLE_FONT
    ws.cell(row=1, column=6).comment = Comment(
        "Se calcula sola: hora_fin menos hora_inicio.", "DEV22"
    )
    return wb


def counts() -> Workbook:  # noqa: PLR0912, PLR0915  (un libro de seis hojas, en orden)
    wb = Workbook()
    moves = movements()
    ins = wb.active
    ins.title = "Instrucciones"
    text_block(
        ins,
        [
            (
                "Aforos de Javier Prado con Los Frutales: el formato que lee la herramienta (DEV22)",
                TITLE,
            ),
            ("", BODY),
            (
                "Para qué sirve: aquí va lo que el software de análisis de video cuente, en la forma "
                "exacta que la herramienta valida (DEV04). Con esto se arma la demanda real de SUMO "
                "y del modelo.",
                BODY,
            ),
            ("", BODY),
            (
                "La idea en una línea: por cada periodo de tiempo, cuántos vehículos de cada clase "
                "hicieron cada movimiento.",
                BOLD,
            ),
            ("", BODY),
            ("Hojas de este libro:", BOLD),
            (
                "• Conteos: la tabla que se llena. Una fila por periodo, movimiento y clase. Ya trae "
                "armado el bloque del primer periodo (23 movimientos por 4 clases = 92 filas), con las "
                "columnas grises puestas. Para otro periodo, copia el bloque entero debajo y cambia "
                "observation_id, start y end.",
                BODY,
            ),
            (
                "• Movimientos: qué es cada movimiento M01 a M23 (de qué acceso y carril viene, a qué "
                "salida va y qué giro hace).",
                BODY,
            ),
            (
                "• Giros: para el caso de que el software cuente por giro y no por carril (ver abajo).",
                BODY,
            ),
            ("• Clases: cómo pasar las clases del software a las 4 clases del caso.", BODY),
            (
                "• Plan observado: para anotar el ciclo y los verdes del semáforo medidos en el video.",
                BODY,
            ),
            ("• Resumen: totales que se calculan solos, para revisar que nada falte.", BODY),
            ("", BODY),
            ("Cada columna de «Conteos»:", BOLD),
            ("• case_id: siempre caso-001 (ya puesto).", BODY),
            (
                "• observation_id: un código único por periodo, por ejemplo V01-0745 (video V01, "
                "periodo que empieza a las 07:45). Todas las filas del mismo periodo llevan el mismo.",
                BODY,
            ),
            ("• source_id: el video_id del inventario (V01, V02…). Dice de qué video salió.", BODY),
            ("• origin: siempre field, porque son datos de campo (ya puesto).", BODY),
            (
                "• start y end: inicio y fin del periodo, con fecha, hora y zona horaria de Lima, "
                "escritos EXACTAMENTE así: 2026-11-05T07:45:00-05:00. Son texto, no fecha de Excel.",
                BODY,
            ),
            ("• movement_id y vehicle_class: ya puestos (columnas grises).", BODY),
            ("• count: el número de vehículos, entero y sin decimales.", BODY),
            ("• quality_state: siempre observed (ya puesto).", BODY),
            ("", BODY),
            (
                "Reglas que la herramienta revisa (si una fila falla, se rechaza el archivo entero y "
                "te dice qué filas corregir):",
                BOLD,
            ),
            (
                "1. Cero y «no se pudo contar» NO son lo mismo. Escribe 0 si no pasó ningún vehículo. "
                "Si un movimiento no se pudo contar (por ejemplo, ese carril no se ve en el video), "
                "BORRA sus filas de ese periodo: la herramienta entiende que faltan y deja el periodo "
                "«incompleto» (no se usa, pero se informa). Una fila con el conteo vacío se rechaza.",
                BODY,
            ),
            ("2. Conteos enteros y no negativos.", BODY),
            (
                "3. end posterior a start. El periodo recomendado es de 15 minutos (900 s), que es "
                "lo que usan los escenarios. La herramienta acepta otros largos y los pasa a veh/h.",
                BODY,
            ),
            (
                "4. Sin filas repetidas: la misma combinación de observation_id, movement_id y "
                "vehicle_class no puede estar dos veces.",
                BODY,
            ),
            (
                "5. Solo los movimientos M01 a M23 y las clases passenger, motorcycle, bus y truck.",
                BODY,
            ),
            ("", BODY),
            (
                "Importante: los movimientos del caso son POR CARRIL. Por ejemplo, de Javier Prado de "
                "este a oeste, de frente, hay 4 movimientos (M02 a M05), uno por carril. Si el software "
                "puede contar por carril (una línea virtual por carril), llena «Conteos» tal cual. Si "
                "solo cuenta por giro (de dónde viene y a dónde va), llena la hoja «Giros» y avísame: "
                "repartir un giro entre sus carriles es una decisión pendiente (D11).",
                BOLD,
            ),
            ("", BODY),
            (
                "El conteo de control (D5): es otro conteo, hecho por otra persona o a mano, de una "
                "parte de los periodos. Va en un archivo aparte con este mismo formato y un source_id "
                "que diga quién lo hizo (por ejemplo, CONTROL-MANUAL-V01).",
                BODY,
            ),
            ("", BODY),
            (
                "Al entregar: guarda la hoja «Conteos» como «CSV UTF-8 (delimitado por comas)». "
                "La herramienta lee ese CSV (en F1 se verá si conviene que lea el Excel directo).",
                BODY,
            ),
        ],
    )
    ws = wb.create_sheet("Conteos")
    header(ws, 1, HEADER, [10, 16, 12, 9, 27, 27, 12, 14, 9, 13])
    fixed = {1: "caso-001", 4: "field", 10: "observed"}
    row = 2
    for m in moves:
        for cls, _, _ in CLASSES:
            for col in range(1, 11):
                cell = ws.cell(row=row, column=col)
                cell.border, cell.font, cell.number_format = BOX, BODY, "@"
                cell.fill = INPUT_FILL
            for col, value in fixed.items():
                ws.cell(row=row, column=col, value=value).fill = FIXED_FILL
            ws.cell(row=row, column=7, value=m["id"]).fill = FIXED_FILL
            ws.cell(row=row, column=8, value=cls).fill = FIXED_FILL
            ws.cell(row=row, column=9).number_format = "0"
            row += 1
    count_rule = DataValidation(
        type="whole",
        operator="greaterThanOrEqual",
        formula1="0",
        allow_blank=True,
        error="El conteo es un entero de 0 en adelante. Si no se pudo contar, borra la fila.",
        errorTitle="Conteo no válido",
        showErrorMessage=True,
    )
    ws.add_data_validation(count_rule)
    count_rule.add(f"I2:I{row + 2000}")
    ws.cell(row=1, column=9).comment = Comment(
        "0 = no pasó ningún vehículo. Si no se pudo contar, borra la fila (vacío se rechaza).",
        "DEV22",
    )
    ws.cell(row=1, column=5).comment = Comment(
        "Texto con zona horaria, por ejemplo 2026-11-05T07:45:00-05:00", "DEV22"
    )
    last = row - 1

    mv = wb.create_sheet("Movimientos")
    header(
        mv,
        1,
        [
            "movement_id",
            "Acceso (de dónde viene)",
            "Carril de entrada (1 = el de la derecha)",
            "Salida (a dónde va)",
            "Giro",
            "Carril en SUMO",
        ],
        [12, 32, 18, 30, 12, 20],
    )
    for r, m in enumerate(moves, start=2):
        for c, key in enumerate(["id", "acceso", "carril", "salida", "giro", "lane"], start=1):
            cell = mv.cell(row=r, column=c, value=m[key])
            cell.font, cell.border = BODY, BOX
    note = len(moves) + 3
    mv.cell(
        row=note,
        column=1,
        value=(
            "Los carriles se numeran desde el borde derecho de la vía, en el sentido en que avanzan "
            "los vehículos. Las entradas menores son calles laterales sin semáforo propio."
        ),
    ).font = EXAMPLE_FONT

    turns = wb.create_sheet("Giros")
    header(
        turns,
        1,
        [
            "giro_id",
            "Acceso (de dónde viene)",
            "Salida (a dónde va)",
            "Giro",
            "Movimientos del caso (por carril)",
        ],
        [9, 32, 30, 12, 26],
    )
    groups: dict[tuple[str, str], list[str]] = {}
    for m in moves:
        groups.setdefault((m["acceso"], m["salida"]), []).append(m["id"])
    gid = 1
    for (acceso, salida), ids in groups.items():
        giro = next(x["giro"] for x in moves if x["id"] == ids[0])
        values = [f"G{gid:02d}", acceso, salida, giro, ", ".join(ids)]
        for c, value in enumerate(values, start=1):
            cell = turns.cell(row=gid + 1, column=c, value=value)
            cell.font, cell.border = BODY, BOX
        gid += 1
    turns.cell(
        row=gid + 2,
        column=1,
        value=(
            "Úsala solo si el software no separa carriles. En ese caso, la tabla de conteo lleva "
            "giro_id en lugar de movement_id, y el reparto entre carriles se decide aparte (D11)."
        ),
    ).font = EXAMPLE_FONT

    cl = wb.create_sheet("Clases")
    header(
        cl,
        1,
        [
            "vehicle_class (del caso)",
            "Nombre",
            "Qué incluye (propuesta)",
            "Clases del software que van aquí (llenar)",
        ],
        [22, 12, 52, 40],
    )
    for r, (cls, name, include) in enumerate(CLASSES, start=2):
        for c, value in enumerate([cls, name, include], start=1):
            cell = cl.cell(row=r, column=c, value=value)
            cell.font, cell.border = BODY, BOX
        cell = cl.cell(row=r, column=4)
        cell.fill, cell.border, cell.font = INPUT_FILL, BOX, BODY
    cl.cell(
        row=7,
        column=1,
        value=(
            "No se cuentan: bicicletas, peatones ni vehículos detenidos que no cruzan. Las mototaxis y "
            "las combis o microbuses se ubican donde decidas (D12): anótalo en la columna amarilla."
        ),
    ).font = EXAMPLE_FONT

    plan = wb.create_sheet("Plan observado")
    header(
        plan,
        1,
        [
            "video_id",
            "ciclo n.º",
            "grupo de verde",
            "inicio del verde (hh:mm:ss del video)",
            "fin del verde (hh:mm:ss del video)",
            "verde (s)",
            "notas",
        ],
        [10, 10, 32, 22, 22, 10, 40],
    )
    groups_case = [g["id"] for g in CASE["green_groups"]]
    group_rule = DataValidation(
        type="list", formula1='"' + ",".join(groups_case) + '"', allow_blank=True
    )
    plan.add_data_validation(group_rule)
    for r in range(2, 102):
        for c in range(1, 8):
            cell = plan.cell(row=r, column=c)
            cell.border, cell.font = BOX, BODY
            cell.fill = FIXED_FILL if c == GREEN_COLUMN else INPUT_FILL
            if c != GREEN_COLUMN:
                cell.number_format = "@"
        plan.cell(
            row=r, column=6
        ).value = f'=IF(OR(D{r}="",E{r}=""),"",ROUND((TIMEVALUE(E{r})-TIMEVALUE(D{r}))*86400,0))'
        plan.cell(row=r, column=6).number_format = "0"
        group_rule.add(plan.cell(row=r, column=3))
    meaning = {
        "jp_este_oeste": "Javier Prado de este a oeste",
        "jp_oeste_este_recto": "Javier Prado de oeste a este, de frente",
        "jp_oeste_este_flecha": "Javier Prado de oeste a este, flecha de giro a la izquierda",
        "frutales_sur": "Los Frutales (verde del lado sur)",
        "frutales_norte": "Los Frutales (verde del lado norte)",
    }
    start = 104
    plan.cell(row=start, column=1, value="Grupos de verde del caso:").font = BOLD
    for i, g in enumerate(CASE["green_groups"], start=1):
        text = f"{g['id']}: {meaning.get(g['id'], g['id'])} (entre {g['min_s']:.0f} y {g['max_s']:.0f} s)"
        plan.cell(row=start + i, column=1, value=text).font = BODY
    plan.cell(
        row=start + len(CASE["green_groups"]) + 2,
        column=1,
        value=(
            "Mide al menos 5 ciclos seguidos. Para cada ciclo, anota el inicio y el fin del verde de "
            "cada grupo con el reloj del video. El verde en segundos se calcula solo."
        ),
    ).font = EXAMPLE_FONT

    res = wb.create_sheet("Resumen")
    header(
        res,
        1,
        [
            "movement_id",
            "passenger",
            "motorcycle",
            "bus",
            "truck",
            "total",
            "conteos vacíos (corregir)",
        ],
        [12, 11, 11, 9, 9, 9, 16],
    )
    for r, m in enumerate(moves, start=2):
        res.cell(row=r, column=1, value=m["id"]).font = BODY
        for c, (cls, _, _) in enumerate(CLASSES, start=2):
            res.cell(
                row=r,
                column=c,
                value=(f'=SUMIFS(Conteos!$I:$I,Conteos!$G:$G,$A{r},Conteos!$H:$H,"{cls}")'),
            )
        res.cell(row=r, column=6, value=f"=SUM(B{r}:E{r})")
        res.cell(
            row=r,
            column=7,
            value=(
                f'=COUNTIFS(Conteos!$G$2:$G${last + 2000},$A{r},Conteos!$I$2:$I${last + 2000},"")'
                f'-COUNTIFS(Conteos!$G$2:$G${last + 2000},$A{r},Conteos!$B$2:$B${last + 2000},"")'
            ),
        )
        for c in range(1, 8):
            res.cell(row=r, column=c).border = BOX
            res.cell(row=r, column=c).font = BODY
    total = len(moves) + 2
    res.cell(row=total, column=1, value="Total").font = BOLD
    for c in range(2, 8):
        letter = get_column_letter(c)
        res.cell(row=total, column=c, value=f"=SUM({letter}2:{letter}{total - 1})").font = BOLD
    res.cell(
        row=total + 2,
        column=1,
        value=(
            "Se calcula solo. «Conteos vacíos» cuenta las filas que ya tienen periodo (observation_id) "
            "pero no tienen conteo. Deben quedar en 0: escribe el conteo o borra la fila."
        ),
    ).font = EXAMPLE_FONT
    return wb


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in (("inventario_videos.xlsx", inventory), ("aforos_frutales.xlsx", counts)):
        target = OUT / name
        if target.exists():
            raise SystemExit(f"{target} ya existe: no se sobrescribe")
        build().save(target)
        print(target)


if __name__ == "__main__":
    main()

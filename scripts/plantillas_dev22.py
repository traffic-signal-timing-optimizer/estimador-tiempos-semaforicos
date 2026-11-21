"""Plantillas de DEV22 para el PO: inventario de videos y aforos con el formato que lee la herramienta.

Uso: python plantillas_dev22.py <raíz del proyecto>
Uso para reemplazar uno: python plantillas_dev22.py <raíz> aforos_frutales.xlsx
Escribe docs/plantillas/dev22/inventario_videos.xlsx y aforos_frutales.xlsx (no sobrescribe salvo los nombrados).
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
REPLACE = set(sys.argv[2:])
"""Archivos que se pueden reemplazar (están en git, así que la versión anterior no se pierde)."""
CASE = json.loads((ROOT / "datos/casos/caso-001/case.json").read_text(encoding="utf-8"))

FONT = "Arial"
GREEN_COLUMN = 6
LEGEND_COLUMN = 9
QUEUE_COUNT_COLUMN = 5
"""Columna de los vehículos detenidos en la hoja «Colas»: número, no texto."""
"""Columna de la leyenda del plan observado, a la derecha de la tabla."""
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


def queue_sheet(wb: Workbook) -> None:
    """Hoja para contar la cola al terminar el rojo (DEV23 F0, D1: el desempeño es la cola)."""
    ws = wb.create_sheet("Colas")
    header(
        ws,
        1,
        [
            "video_id",
            "ciclo n.º",
            "línea de entrada",
            "fin del rojo (hh:mm:ss del video)",
            "vehículos detenidos",
            "la cola sale de la imagen",
            "notas",
        ],
        [10, 10, 16, 22, 12, 16, 40],
    )
    lines = DataValidation(type="list", formula1='"L1,L3,L5,L7"', allow_blank=True)
    seen = DataValidation(type="list", formula1='"sí,no"', allow_blank=True)
    count = DataValidation(
        type="whole", operator="greaterThanOrEqual", formula1="0", allow_blank=True
    )
    for dv in (lines, seen, count):
        ws.add_data_validation(dv)
    for r in range(2, 202):
        for c in range(1, 8):
            cell = ws.cell(row=r, column=c)
            cell.border, cell.font, cell.fill = BOX, BODY, INPUT_FILL
            if c != QUEUE_COUNT_COLUMN:
                cell.number_format = "@"
        lines.add(ws.cell(row=r, column=3))
        count.add(ws.cell(row=r, column=QUEUE_COUNT_COLUMN))
        seen.add(ws.cell(row=r, column=6))
    legend = LEGEND_COLUMN
    ws.column_dimensions[get_column_letter(legend)].width = 80
    notes = [
        ("Cómo contar la cola (DEV23):", BOLD),
        (
            "En el instante en que termina el rojo de un acceso (empieza su verde), cuenta los "
            "vehículos detenidos en ese acceso, en todos sus carriles.",
            BODY,
        ),
        ("Detenido: quieto o casi quieto, esperando el verde.", BODY),
        (
            "Si la cola sigue más allá de lo que se ve en la imagen, escribe «sí» en la columna F: "
            "ese ciclo no entra al promedio, porque la cola real es mayor.",
            BODY,
        ),
        ("Líneas de entrada:", BOLD),
        ("L7: Javier Prado de este a oeste", BODY),
        ("L5: Javier Prado de oeste a este", BODY),
        ("L3: Los Frutales de norte a sur", BODY),
        ("L1: Los Frutales de sur a norte", BODY),
        (
            "Basta con algunos ciclos por acceso y periodo, por ejemplo 3. La hora va con el reloj "
            "del video; la herramienta la pasa a hora de Lima con el inventario.",
            EXAMPLE_FONT,
        ),
    ]
    for row, (text, font) in enumerate(notes, start=1):
        cell = ws.cell(row=row, column=legend, value=text)
        cell.font, cell.alignment = font, WRAP


def plan_sheet(wb: Workbook) -> None:
    """Hoja para anotar los verdes observados en el video."""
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
    # La leyenda va a la derecha (columna I), no debajo: al guardar la hoja como CSV, lo de
    # debajo se leería como filas de medidas (hallazgo de DEV22, prueba con Excel).
    start, legend = 1, LEGEND_COLUMN
    plan.column_dimensions[get_column_letter(legend)].width = 70
    plan.cell(row=start, column=legend, value="Grupos de verde del caso:").font = BOLD
    for i, g in enumerate(CASE["green_groups"], start=1):
        text = f"{g['id']}: {meaning.get(g['id'], g['id'])} (entre {g['min_s']:.0f} y {g['max_s']:.0f} s)"
        plan.cell(row=start + i, column=legend, value=text).font = BODY
    plan.cell(
        row=start + len(CASE["green_groups"]) + 2,
        column=legend,
        value=(
            "Mide al menos 5 ciclos seguidos. Para cada ciclo, anota el inicio y el fin del verde de "
            "cada grupo con el reloj del video. El verde en segundos se calcula solo."
        ),
    ).font = EXAMPLE_FONT


LINES_IN = {
    "88161175#3": "L1",
    "282567283#5": "L3",
    "1183810724#2": "L5",
    "279893869#6": "L7",
}
"""Línea de entrada del software de conteo por acceso, confirmada por el PO (acta DEV22 F0, sección 9)."""
LINES_OUT = {
    "282567282#2": "L2",
    "88160954#4": "L4",
    "282567279#1": "L6",
    "1290849747#3": "L8",
}
"""Línea de salida del software de conteo por salida, confirmada por el PO."""
SOFTWARE_CLASS = {"passenger": "Autos", "motorcycle": "Motos", "bus": "Buses", "truck": "Camiones"}
COUNT_HEADER = [
    "case_id",
    "observation_id",
    "source_id",
    "start",
    "end",
    "linea_entrada",
    "linea_salida",
    "vehicle_class",
    "count",
]


def pairs() -> list[dict[str, object]]:
    """Pares de líneas del software (entrada, salida) con sus movimientos por carril, en orden."""
    found: dict[tuple[str, str], dict[str, object]] = {}
    for m, raw in zip(movements(), CASE["movements"], strict=True):
        entry = LINES_IN.get(raw["approach_id"])
        if entry is None:
            continue
        key = (entry, LINES_OUT[raw["outgoing_edges"][0]])
        pair = found.setdefault(
            key,
            {
                "entrada": key[0],
                "salida": key[1],
                "acceso": m["acceso"],
                "destino": m["salida"],
                "giro": m["giro"],
                "movimientos": [],
            },
        )
        pair["movimientos"].append(m["id"])  # type: ignore[union-attr]
    return list(found.values())


def counts() -> Workbook:  # noqa: PLR0912, PLR0915  (un libro de ocho hojas, en orden)
    wb = Workbook()
    moves = movements()
    plist = pairs()
    lane_of: dict[str, tuple[str, int, int]] = {}
    for p in plist:
        ids = p["movimientos"]
        for k, mid in enumerate(ids, start=1):  # type: ignore[arg-type]
            lane_of[mid] = (f"{p['entrada']}→{p['salida']}", k, len(ids))  # type: ignore[arg-type]
    ins = wb.active
    ins.title = "Instrucciones"
    text_block(
        ins,
        [
            (
                "Aforos de Javier Prado con Los Frutales: lo que entrega el software de conteo (DEV22)",
                TITLE,
            ),
            ("", BODY),
            (
                "Para qué sirve: aquí va lo que cuente el software de análisis de video, tal como lo "
                "entrega: cuántos vehículos cruzaron cada línea de entrada y salieron por cada línea "
                "de salida. La herramienta lo pasa después a los movimientos por carril que usan SUMO "
                "y el modelo (eso lo hace la herramienta, no tú).",
                BODY,
            ),
            ("", BODY),
            (
                "La idea en una línea: por cada periodo de tiempo, cuántos vehículos de cada clase "
                "fueron de cada línea de entrada a cada línea de salida.",
                BOLD,
            ),
            ("", BODY),
            ("Hojas de este libro:", BOLD),
            (
                "• Conteos: la tabla que se llena. Una fila por periodo, par de líneas y clase. Ya trae "
                f"armado el bloque del primer periodo ({len(plist)} pares por 4 clases = "
                f"{len(plist) * 4} filas). Para otro periodo, copia el bloque entero debajo y cambia "
                "observation_id, source_id, start y end.",
                BODY,
            ),
            ("• Líneas: qué es cada línea L1 a L8 (las que marcaste en la imagen del dron).", BODY),
            (
                "• Pares: los recorridos que se cuentan y en qué movimientos por carril se convierten.",
                BODY,
            ),
            ("• Movimientos: los 23 movimientos del caso, con su par de líneas.", BODY),
            ("• Clases: las 4 clases del software y su nombre en el caso.", BODY),
            ("• Plan observado: para anotar los verdes del semáforo medidos en el video.", BODY),
            (
                "• Colas: los vehículos detenidos al terminar el rojo, en algunos ciclos (DEV23).",
                BODY,
            ),
            (
                "• Resumen: totales por par y cómo quedará el reparto por carril. Se calcula solo.",
                BODY,
            ),
            ("", BODY),
            ("Cada columna de «Conteos»:", BOLD),
            ("• case_id: siempre caso-001 (ya puesto).", BODY),
            (
                "• observation_id: un código único por periodo, por ejemplo V01-0745 (video V01, "
                "periodo que empieza a las 07:45). Todas las filas del mismo periodo llevan el mismo.",
                BODY,
            ),
            ("• source_id: el video_id del inventario (V01, V02…). Dice de qué video salió.", BODY),
            (
                "• start y end: inicio y fin del periodo, con fecha, hora y zona horaria de Lima, "
                "escritos EXACTAMENTE así: 2026-11-05T07:45:00-05:00. Son texto, no fecha de Excel.",
                BODY,
            ),
            ("• linea_entrada, linea_salida y vehicle_class: ya puestas (columnas grises).", BODY),
            ("• count: el número de vehículos que da el software, entero y sin decimales.", BODY),
            ("", BODY),
            ("Reglas que la herramienta revisa:", BOLD),
            (
                "1. Cero y «no se pudo contar» NO son lo mismo. Escribe 0 si no pasó ningún vehículo. "
                "Si un par no se pudo contar en un periodo, BORRA sus filas: la herramienta deja ese "
                "periodo «incompleto» (no se usa, pero se informa). Una fila con el conteo vacío se "
                "rechaza.",
                BODY,
            ),
            ("2. Conteos enteros y no negativos.", BODY),
            (
                "3. end posterior a start. El periodo recomendado es de 15 minutos (900 s), que es "
                "lo que usan los escenarios.",
                BODY,
            ),
            (
                "4. Sin filas repetidas: el mismo periodo, par y clase no puede estar dos veces.",
                BODY,
            ),
            (
                f"5. Solo los {len(plist)} pares de la hoja «Pares». Si el software da otro par (por "
                "ejemplo, una vuelta en U o un giro prohibido), es un error de conteo: la herramienta "
                "lo rechaza y lo informa.",
                BODY,
            ),
            ("", BODY),
            ("Decisiones del PO que usa esta planilla (acta DEV22 F0, secciones 8 y 9):", BOLD),
            (
                "• El software no ve carriles. La herramienta reparte cada par en partes iguales "
                "entre sus carriles (D11). Si no da exacto, el vehículo que sobra va al carril de la "
                "derecha primero, luego al siguiente. Ejemplo: 10 vehículos en 3 carriles = 4, 3 y 3.",
                BODY,
            ),
            (
                "• Las calles laterales (movimientos M10, M18 y M19) no se cuentan: solo cuenta lo que "
                "pasa por las líneas L1 a L8.",
                BODY,
            ),
            (
                "• Las clases del software (autos, motos, buses y camiones) son las mismas del caso (D12).",
                BODY,
            ),
            ("", BODY),
            (
                "Al entregar: guarda la hoja «Conteos» como «CSV UTF-8 (delimitado por comas)». "
                "La herramienta lee ese CSV.",
                BODY,
            ),
        ],
    )

    ws = wb.create_sheet("Conteos")
    header(ws, 1, COUNT_HEADER, [10, 16, 12, 27, 27, 14, 13, 14, 9])
    row = 2
    for p in plist:
        for cls, _, _ in CLASSES:
            for col in range(1, 10):
                cell = ws.cell(row=row, column=col)
                cell.border, cell.font, cell.number_format = BOX, BODY, "@"
                cell.fill = INPUT_FILL
            for col, value in ((1, "caso-001"), (6, p["entrada"]), (7, p["salida"]), (8, cls)):
                ws.cell(row=row, column=col, value=value).fill = FIXED_FILL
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
    ws.cell(row=1, column=4).comment = Comment(
        "Texto con zona horaria, por ejemplo 2026-11-05T07:45:00-05:00", "DEV22"
    )
    last = row - 1 + 2000

    li = wb.create_sheet("Líneas")
    header(li, 1, ["Línea", "Tipo", "Qué es", "Calle en SUMO"], [8, 10, 46, 18])
    lines = sorted(
        [(v, "entrada", ACCESSES[k], k) for k, v in LINES_IN.items()]
        + [(v, "salida", EXITS[k], k) for k, v in LINES_OUT.items()]
    )
    for r, values in enumerate(lines, start=2):
        for c, value in enumerate(values, start=1):
            cell = li.cell(row=r, column=c, value=value)
            cell.font, cell.border = BODY, BOX
    li.cell(
        row=len(lines) + 3,
        column=1,
        value=(
            "Son las líneas que el PO marcó sobre la imagen del dron (L5 y L6 dichas por el PO; el "
            "resto confirmadas por el PO el 2026-11-21)."
        ),
    ).font = EXAMPLE_FONT

    pr = wb.create_sheet("Pares")
    header(
        pr,
        1,
        [
            "Entrada",
            "Salida",
            "De dónde viene",
            "A dónde va",
            "Giro",
            "Carriles",
            "Movimientos del caso (carril 1 = derecha)",
        ],
        [9, 8, 32, 30, 11, 9, 30],
    )
    for r, p in enumerate(plist, start=2):
        ids = p["movimientos"]
        values = [
            p["entrada"],
            p["salida"],
            p["acceso"],
            p["destino"],
            p["giro"],
            len(ids),  # type: ignore[arg-type]
            ", ".join(ids),  # type: ignore[arg-type]
        ]
        for c, value in enumerate(values, start=1):
            cell = pr.cell(row=r, column=c, value=value)
            cell.font, cell.border = BODY, BOX
    pr.cell(
        row=len(plist) + 3,
        column=1,
        value=(
            "No hay más pares: no hay vueltas en U y Javier Prado de este a oeste no puede girar a la "
            "izquierda (prohibido). Confirmado por el PO el 2026-11-21."
        ),
    ).font = EXAMPLE_FONT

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
            "Par de líneas",
            "Parte del par",
            "Carril en SUMO",
        ],
        [12, 32, 18, 30, 12, 12, 22, 20],
    )
    for r, m in enumerate(moves, start=2):
        if m["id"] in lane_of:
            pair, k, n = lane_of[m["id"]]
            share = f"carril {k} de {n}" if n > 1 else "todo el par"
        else:
            pair, share = "sin línea", "no se cuenta (calle lateral)"
        values = [m["id"], m["acceso"], m["carril"], m["salida"], m["giro"], pair, share, m["lane"]]
        for c, value in enumerate(values, start=1):
            cell = mv.cell(row=r, column=c, value=value)
            cell.font, cell.border = BODY, BOX
    mv.cell(
        row=len(moves) + 3,
        column=1,
        value=(
            "Los carriles se numeran desde el borde derecho de la vía, en el sentido en que avanzan "
            "los vehículos. Las entradas menores son calles laterales sin semáforo propio: el PO "
            "decidió no contarlas."
        ),
    ).font = EXAMPLE_FONT

    cl = wb.create_sheet("Clases")
    header(
        cl,
        1,
        ["vehicle_class (en la tabla)", "Clase del software", "Qué incluye"],
        [24, 20, 60],
    )
    for r, (cls, _, include) in enumerate(CLASSES, start=2):
        for c, value in enumerate([cls, SOFTWARE_CLASS[cls], include], start=1):
            cell = cl.cell(row=r, column=c, value=value)
            cell.font, cell.border = BODY, BOX
    cl.cell(
        row=7,
        column=1,
        value=(
            "El software reconoce estas cuatro clases, las mismas del caso (D12). Lo que el software "
            "ponga en cada clase se acepta tal cual. No se cuentan bicicletas ni peatones."
        ),
    ).font = EXAMPLE_FONT

    plan_sheet(wb)
    queue_sheet(wb)

    res = wb.create_sheet("Resumen")
    res.cell(row=1, column=1, value="1. Totales por par de líneas").font = BOLD
    names = ["Par", "passenger", "motorcycle", "bus", "truck", "total", "conteos vacíos (corregir)"]
    header(res, 2, names, [13, 11, 11, 9, 9, 9, 16])

    def area(letter: str) -> str:
        return f"Conteos!${letter}$2:${letter}${last}"

    first = 3
    for r, p in enumerate(plist, start=first):
        res.cell(row=r, column=1, value=f"{p['entrada']}→{p['salida']}").font = BODY
        for c, (cls, _, _) in enumerate(CLASSES, start=2):
            res.cell(
                row=r,
                column=c,
                value=(
                    f'=SUMIFS({area("I")},{area("F")},"{p["entrada"]}",'
                    f'{area("G")},"{p["salida"]}",{area("H")},"{cls}")'
                ),
            )
        res.cell(row=r, column=6, value=f"=SUM(B{r}:E{r})")
        res.cell(
            row=r,
            column=7,
            value=(
                f'=COUNTIFS({area("F")},"{p["entrada"]}",{area("G")},"{p["salida"]}",{area("I")},"")'
                f'-COUNTIFS({area("F")},"{p["entrada"]}",{area("G")},"{p["salida"]}",{area("B")},"")'
            ),
        )
        for c in range(1, 8):
            res.cell(row=r, column=c).border = BOX
            res.cell(row=r, column=c).font = BODY
    total = first + len(plist)
    res.cell(row=total, column=1, value="Total").font = BOLD
    for c in range(2, 8):
        letter = get_column_letter(c)
        res.cell(
            row=total, column=c, value=f"=SUM({letter}{first}:{letter}{total - 1})"
        ).font = BOLD
    pair_row = {f"{p['entrada']}→{p['salida']}": first + i for i, p in enumerate(plist)}

    top = total + 3
    res.cell(
        row=top,
        column=1,
        value="2. Cómo quedará por carril (reparto en partes iguales, D11; lo hace la herramienta)",
    ).font = BOLD
    header(res, top + 1, ["movement_id", "passenger", "motorcycle", "bus", "truck", "total", "Par"])
    for r, m in enumerate(moves, start=top + 2):
        res.cell(row=r, column=1, value=m["id"])
        if m["id"] in lane_of:
            pair, k, n = lane_of[m["id"]]
            source = pair_row[pair]
            for c in range(2, 6):
                letter = get_column_letter(c)
                res.cell(
                    row=r,
                    column=c,
                    value=f"=INT({letter}${source}/{n})+IF({k}<=MOD({letter}${source},{n}),1,0)",
                )
            res.cell(row=r, column=6, value=f"=SUM(B{r}:E{r})")
            res.cell(row=r, column=7, value=pair)
        else:
            res.cell(row=r, column=7, value="no se cuenta (calle lateral)")
        for c in range(1, 8):
            res.cell(row=r, column=c).border = BOX
            res.cell(row=r, column=c).font = BODY
    res.freeze_panes = "A3"  # la cabecera de la parte 1 queda fija
    res.cell(
        row=top + len(moves) + 3,
        column=1,
        value=(
            "Se calcula solo. «Conteos vacíos» cuenta las filas que ya tienen periodo pero no tienen "
            "conteo: deben quedar en 0. La parte 2 suma todos los periodos; la herramienta hace el "
            "mismo reparto periodo por periodo."
        ),
    ).font = EXAMPLE_FONT
    return wb


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in (("inventario_videos.xlsx", inventory), ("aforos_frutales.xlsx", counts)):
        target = OUT / name
        if target.exists() and name not in REPLACE:
            print(f"{target} ya existe: no se sobrescribe")
            continue
        build().save(target)
        print(target)


if __name__ == "__main__":
    main()

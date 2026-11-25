"""Vista de la consulta: HTML estático de una consulta publicada (DEV21 F1; D1 de F0; QA30).

«Consulta presenta aceptación directa, corregida o rechazo y motivo; no muestra demora como
predicción sin corrida asociada» (diseño técnico, «Vistas y experiencia»).

La página está escrita para alguien que conoce el cruce pero no la herramienta. Muestra, en este
orden:

- el estado en palabras, con símbolo y texto (el color nunca es el único indicador), y por qué;
- un resumen en una frase por sentido: ciclo y verdes, frente al plan actual si se conoce;
- los tiempos sugeridos, tramo por tramo: qué pasa en cada uno, en qué segundos del ciclo, cuánto
  dura, cuánto dura hoy, qué propuso el modelo y qué ajustaron las reglas;
- el verde, el ámbar y el rojo de cada sentido, y una franja del ciclo por sentido;
- la demanda pedida, por entrada y por movimiento, con la composición en porcentajes;
- cuánto tardó el cálculo, qué modelo se usó y dónde está guardado;
- los datos técnicos para verificar (plegados) y las palabras de la página.

Sin el caso (``context`` vacío) la página se arma igual, con los identificadores de los tramos y
sin lo que solo el caso sabe (qué pasa en cada tramo, ámbar y rojo). Los nombres de las calles
salen de ``nombres.json`` del caso, nunca del código.

**Nunca** muestra una demora, una cola ni otra cifra de tráfico: una consulta no se simula. Lo dice
con un texto fijo. Una solicitud que no cumplía su contrato se muestra igual: lo que se pueda leer
de ella, escapado.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import cast

from semaforo.app.html_page import (
    Html,
    Tone,
    bullet_list,
    code,
    definition_list,
    element,
    heading,
    page,
    paragraph,
    status,
    table,
)
from semaforo.caso.case_names import CaseNames
from semaforo.dominio.case import Case, GreenGroup, Slot
from semaforo.estimacion.response import PlanResponse, ResponseStatus
from semaforo.estimacion.store import StoredQuery

__all__ = ["NO_DELAY", "STATES", "QueryViewContext", "render_query"]

STATES: dict[ResponseStatus, tuple[Tone, str, str]] = {
    "accepted": (
        "ok",
        "Aceptada tal cual",
        "La propuesta del modelo cumple todas las reglas del cruce: se entrega sin cambios.",
    ),
    "corrected": (
        "warn",
        "Corregida",
        "Las reglas del cruce ajustaron la propuesta del modelo para que el semáforo la pueda "
        "usar: se entrega el plan ajustado. Abajo se ve qué cambió y por qué.",
    ),
    "rejected": (
        "bad",
        "Rechazada",
        "Las reglas no pudieron dejar un plan válido, o el plan propuesto no conviene frente al "
        "plan actual: no se entrega plan.",
    ),
    "invalid_input": (
        "bad",
        "Solicitud inválida",
        "La solicitud no cumple su formato: no se consultó al modelo.",
    ),
    "out_of_domain": (
        "bad",
        "Fuera de lo que el cruce admite",
        "La demanda está fuera de lo que el cruce admite: no se consultó al modelo.",
    ),
    "failed": (
        "bad",
        "Falló el modelo",
        "El modelo no pudo proponer un plan: no se entrega plan.",
    ),
}
SAME_S = 0.05
"""Un cambio menor que este (s) se muestra como «ninguno»: el plan final se redondea a 1 s."""
NO_DELAY = (
    "Esta página no dice cuánto esperarán los vehículos ni qué colas habrá: una consulta no se "
    "simula. Eso solo se sabe probando el plan en el simulador SUMO (comando evaluate run)."
)
STAGES = {
    "request": "Leer la solicitud",
    "domain": "Revisar que la demanda esté dentro de lo que el cruce admite",
    "predict": "El modelo propone los tiempos",
    "correct": "Las reglas del cruce revisan y ajustan",
    "compare": "Comparar con el plan actual",
    "total": "Total",
}
ORIGINS = {
    "synthetic": "sintética: inventada para probar la herramienta, no medida en el cruce",
    "field": "de campo: medida en el cruce",
}
GLOSSARY: tuple[tuple[str, str], ...] = (
    ("Ciclo", "Una vuelta completa del semáforo: después se repite igual."),
    (
        "Tramo",
        "Cada parte del ciclo, en orden (t1, t2…). En cada tramo unas luces están en verde, "
        "otras en ámbar y otras en rojo.",
    ),
    (
        "Sentido",
        "Por dónde y hacia dónde van los vehículos: por ejemplo, de este a oeste. Un mismo "
        "sentido puede tener dos luces: una de frente y una flecha de giro.",
    ),
    ("Verde", "Tiempo en que ese sentido puede avanzar."),
    ("Ámbar", "Luz amarilla: aviso de que viene el rojo. Su duración es fija."),
    ("Rojo", "Tiempo en que ese sentido espera mientras pasan los demás."),
    ("Todo rojo", "Unos segundos con todas las luces en rojo, para que el cruce quede libre."),
    (
        "Vehículos por hora",
        "Cuántos vehículos pasarían en una hora a ese ritmo. Se mide en 15 minutos y se "
        "expresa por hora.",
    ),
    ("Movimiento", "Un camino por el cruce: de qué entrada viene un vehículo y a dónde va."),
    ("Plan actual", "Los tiempos que usa hoy el semáforo del cruce."),
    (
        "Modelo",
        "El programa que aprendió de miles de simulaciones a proponer los tiempos variables "
        "según la demanda.",
    ),
    (
        "Reglas del cruce",
        "Los límites que todo plan debe cumplir: mínimo y máximo de cada tramo y de cada verde, "
        "ámbares y todo rojo fijos, largo del ciclo y segundos enteros.",
    ),
)


@dataclass(frozen=True)
class QueryViewContext:
    """Lo que la página sabe además de la consulta: el caso, sus nombres y el plan actual."""

    case: Case | None = None
    names: CaseNames | None = None
    current: Mapping[str, float] | None = None
    """Duración de cada tramo en el plan actual."""
    current_note: str | None = None
    """Por qué no se muestra el plan actual, si no se pudo leer."""
    bundle_path: str | None = None
    """Dónde está guardado el modelo, para mostrarlo."""


# --- formato -------------------------------------------------------------------------------------


def _s(value: float | None) -> str:
    """Segundos para leer: enteros sin decimales, el resto con un decimal y coma."""
    if value is None:
        return "—"
    if abs(value - round(value)) < 1e-9:  # noqa: PLR2004
        return str(round(value))
    return f"{value:.1f}".replace(".", ",")


def _ms(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _and(items: Sequence[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def _mapping(value: object) -> Mapping[str, object]:
    return cast("Mapping[str, object]", value) if isinstance(value, Mapping) else {}


def _rows(value: object) -> Sequence[object]:
    return cast("Sequence[object]", value) if isinstance(value, list) else []


def _text(value: object) -> str:
    return "—" if value is None else str(value)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _when(moment: datetime, names: CaseNames | None) -> str:
    if names is not None and names.local_time is not None:
        zone = timezone(timedelta(hours=names.local_time.utc_offset_h))
        return f"{moment.astimezone(zone):%Y-%m-%d %H:%M} ({names.local_time.label})"
    return f"{moment.astimezone(UTC):%Y-%m-%d %H:%M} (hora UTC)"


def _when_text(value: object, names: CaseNames | None) -> str:
    if not isinstance(value, str):
        return _text(value)
    try:
        return _when(datetime.fromisoformat(value), names)
    except ValueError:
        return value


# --- lo que sabe el caso -------------------------------------------------------------------------


def _group_name(group: GreenGroup, names: CaseNames | None) -> str:
    return names.green_groups.get(group.id, group.id) if names is not None else group.id


def _groups(case: Case) -> list[GreenGroup]:
    return [g for g in case.green_groups if g.purpose == "vehicle"]


def _signals(case: Case, slot_ids: Sequence[str]) -> set[tuple[str, int]]:
    """Las señales (semáforo, posición) en verde en todos los tramos del grupo."""
    by_id = {slot.id: slot for slot in case.slots}
    common: set[tuple[str, int]] | None = None
    for slot_id in slot_ids:
        greens = {
            (state.tls_id, index)
            for state in by_id[slot_id].states
            for index, light in enumerate(state.state)
            if light in "Gg"
        }
        common = greens if common is None else common & greens
    return common or set()


def _amber_slot(case: Case, group: GreenGroup) -> Slot | None:
    """El tramo de ámbar del grupo: el que sigue a su último verde, si sus señales van en ámbar."""
    order = [slot.id for slot in case.slots]
    last = max(order.index(slot_id) for slot_id in group.slot_ids)
    following = case.slots[(last + 1) % len(case.slots)]
    if following.id in group.slot_ids:
        return None
    signals = _signals(case, group.slot_ids)
    for state in following.states:
        for tls_id, index in signals:
            if tls_id == state.tls_id and index < len(state.state) and state.state[index] in "yY":
                return following
    return None


def _slot_meaning(case: Case, names: CaseNames | None, slot: Slot) -> str:
    groups = _groups(case)
    green = [_group_name(g, names) for g in groups if slot.id in g.slot_ids]
    amber_slots = {g.id: _amber_slot(case, g) for g in groups}
    amber = [
        _group_name(g, names)
        for g in groups
        if (found := amber_slots[g.id]) is not None and found.id == slot.id
    ]
    if amber and green:
        return f"Ámbar para {_and(amber)}. {_and(green)}: sigue en verde"
    if amber:
        return f"Ámbar para {_and(amber)}"
    if green:
        return f"Verde para {_and(green)}"
    if all(set(state.state) <= {"r", "R"} for state in slot.states):
        return "Todo en rojo: nadie avanza, para que el cruce quede libre"
    return "Ningún sentido del cruce empieza ni termina aquí"


def _adjustment(  # noqa: PLR0911  (una razón por regla)
    slot: Slot | None, before: float | None, after: float | None, tick: float
) -> str:
    if before is None:
        return "ninguno: es fijo"
    if after is None:
        return "sin plan final"
    change = after - before
    if abs(change) < SAME_S:
        return "ninguno"
    if abs(change) < tick:
        return f"redondeo a segundos enteros ({change:+.1f} s)".replace(".", ",")
    if slot is not None and abs(after - slot.min_s) < SAME_S:
        return f"subido al mínimo del tramo ({_s(slot.min_s)} s)"
    if slot is not None and abs(after - slot.max_s) < SAME_S:
        return f"bajado al máximo del tramo ({_s(slot.max_s)} s)"
    return f"ajustado para cumplir el ciclo o los verdes ({_s(change)} s)"


# --- secciones -----------------------------------------------------------------------------------


def _slot_order(response: PlanResponse, context: QueryViewContext) -> list[str]:
    if context.case is not None:
        return [slot.id for slot in context.case.slots]
    original = response.original_variable_durations_s or {}
    final = response.plan.slot_durations_s if response.plan is not None else {}
    return sorted(set(original) | set(final), key=lambda s: (len(s), s))


def _reasons(response: PlanResponse, context: QueryViewContext) -> list[Html]:
    if response.errors:
        return [
            table(
                "Motivos y avisos",
                ["Código", "Dónde", "Explicación"],
                [[e.code, e.field or "—", e.message] for e in response.errors],
            )
        ]
    if response.status == "accepted":
        return [paragraph(["La propuesta ya cumplía todas las reglas: se entrega tal cual."])]
    if response.status != "corrected" or response.plan is None:
        return [paragraph(["La herramienta no dejó un aviso con más detalle."])]
    original = response.original_variable_durations_s or {}
    final = response.plan.slot_durations_s
    tick = context.case.tick_s if context.case is not None else 1.0
    changes = {
        slot_id: final[slot_id] - before
        for slot_id, before in original.items()
        if slot_id in final and abs(final[slot_id] - before) >= SAME_S
    }
    if not changes:
        return [paragraph(["Las reglas no cambiaron ningún tramo."])]
    if all(abs(change) < tick for change in changes.values()):
        example = max(changes, key=lambda slot_id: abs(changes[slot_id]))
        largest = abs(changes[example])
        return [
            paragraph(
                [
                    "El modelo propone tiempos con décimas de segundo (por ejemplo, "
                    f"{_s(original[example])} s en {example}), pero el semáforo trabaja en "
                    f"segundos enteros. Las reglas redondearon cada tramo; el cambio más grande "
                    f"fue de {_s(round(largest, 1))} s. Ninguna otra regla se incumplió."
                ]
            )
        ]
    return [
        paragraph(
            [
                "Las reglas ajustaron estos tramos para que el plan cumpla los mínimos, los "
                "máximos y el largo del ciclo: "
                + _and(
                    [f"{slot_id} ({_s(round(change, 1))} s)" for slot_id, change in changes.items()]
                )
                + ". La tabla «Tiempos sugeridos» dice cuál regla aplicó en cada uno."
            ]
        )
    ]


def _summary(response: PlanResponse, context: QueryViewContext) -> list[Html]:
    plan = response.plan
    if plan is None:
        return [paragraph(["No se entrega plan: ver «Por qué» arriba."], css="resumen")]
    current = context.current
    cycle = f"El semáforo da una vuelta completa cada {_s(plan.cycle_s)} s"
    if current is not None:
        cycle += f" (el plan actual: {_s(sum(current.values()))} s)"
    items: list[Html | str] = []
    case = context.case
    order = [g.id for g in case.green_groups] if case is not None else []
    greens = sorted(
        plan.greens_s.items(),
        key=lambda kv: (order.index(kv[0]) if kv[0] in order else len(order), kv[0]),
    )
    for group_id, value in greens:
        group = next((g for g in case.green_groups if g.id == group_id), None) if case else None
        label = _group_name(group, context.names) if group is not None else group_id
        line = f"{label}: {_s(value)} s de verde"
        if group is not None and current is not None:
            line += f" (hoy {_s(sum(current.get(s, 0.0) for s in group.slot_ids))} s)"
        items.append(line)
    return [
        paragraph([cycle + ". Cada sentido tiene este verde:"], css="resumen"),
        bullet_list(items),
    ]


def _plan_table(response: PlanResponse, context: QueryViewContext) -> list[Html]:
    original = response.original_variable_durations_s or {}
    final = response.plan.slot_durations_s if response.plan is not None else {}
    order = _slot_order(response, context)
    if not order or (response.plan is None and not original):
        return [paragraph(["No hay propuesta ni plan: la consulta no llegó a proponer."])]
    case, current = context.case, context.current
    slots = {slot.id: slot for slot in case.slots} if case is not None else {}
    tick = case.tick_s if case is not None else 1.0
    headers = ["Tramo"]
    if case is not None:
        headers += ["Qué pasa", "Segundos del ciclo"]
    headers.append("Duración sugerida (s)")
    if current is not None:
        headers.append("Plan actual (s)")
    headers += ["Lo que propuso el modelo (s)", "Ajuste de las reglas"]
    rows: list[list[Html | str]] = []
    start = 0.0
    for slot_id in order:
        slot = slots.get(slot_id)
        before, after = original.get(slot_id), final.get(slot_id)
        row: list[Html | str] = [slot_id]
        if case is not None and slot is not None:
            span = "—" if after is None else f"{_s(start)} a {_s(start + after)}"
            row += [_slot_meaning(case, context.names, slot), span]
        row.append(_s(after))
        if current is not None:
            row.append(_s(current.get(slot_id)))
        proposed = _s(before) if before is not None else "no lo propone: fijo del cruce"
        row += [proposed, _adjustment(slot, before, after, tick)]
        rows.append(row)
        start += after or 0.0
    numeric = {i for i, h in enumerate(headers) if h.endswith("(s)") and "modelo" not in h}
    parts = [
        table(
            "Tiempos sugeridos, tramo por tramo",
            headers,
            rows,
            numeric=frozenset(numeric),
            row_headers=True,
        ),
        paragraph(
            [
                "El modelo solo propone los tramos variables. Los demás (ámbar y todo rojo) son "
                "fijos: los pone el cruce y el modelo no los cambia. «Duración sugerida» es el "
                "plan que se entrega: lo que propuso el modelo, después de las reglas."
            ],
            css="nota",
        ),
    ]
    if context.current_note is not None:
        parts.append(paragraph([context.current_note], css="nota"))
    return parts


def _lights(case: Case, group: GreenGroup, slot_id: str) -> tuple[str, str]:
    if slot_id in group.slot_ids:
        return "Verde", "luz verde"
    amber = _amber_slot(case, group)
    if amber is not None and amber.id == slot_id:
        return "Ámbar", "luz ambar"
    return "Rojo", "luz rojo"


def _directions(response: PlanResponse, context: QueryViewContext) -> list[Html]:
    plan = response.plan
    if plan is None:
        return [paragraph(["No hay plan: no hay verdes, ámbares ni rojos que mostrar."])]
    case, names, current = context.case, context.names, context.current
    if case is None:
        return [
            table(
                "Verde de cada sentido (s)",
                ["Sentido", "Verde"],
                [[group, _s(value)] for group, value in sorted(plan.greens_s.items())],
                numeric=frozenset({1}),
                row_headers=True,
            ),
            paragraph([f"Ciclo: {_s(plan.cycle_s)} s."]),
        ]
    durations = plan.slot_durations_s
    headers = ["Sentido", "Verde (s)", "Ámbar (s)", "Rojo (s)", "Total = ciclo (s)"]
    if current is not None:
        headers += ["Verde hoy (s)", "Rojo hoy (s)"]
    rows: list[list[Html | str]] = []
    for group in _groups(case):
        green = plan.greens_s.get(group.id, sum(durations.get(s, 0.0) for s in group.slot_ids))
        amber_slot = _amber_slot(case, group)
        amber = durations.get(amber_slot.id, 0.0) if amber_slot is not None else 0.0
        red = plan.cycle_s - green - amber
        row: list[Html | str] = [
            _group_name(group, names),
            _s(green),
            _s(amber),
            _s(red),
            _s(plan.cycle_s),
        ]
        if current is not None:
            green_now = sum(current.get(s, 0.0) for s in group.slot_ids)
            amber_now = current.get(amber_slot.id, 0.0) if amber_slot is not None else 0.0
            row += [_s(green_now), _s(sum(current.values()) - green_now - amber_now)]
        rows.append(row)
    parts = [
        table(
            "Verde, ámbar y rojo de cada sentido",
            headers,
            rows,
            numeric=frozenset(range(1, len(headers))),
            row_headers=True,
        ),
        paragraph(
            [
                "Rojo es el resto del ciclo: ciclo menos verde menos ámbar. Incluye el tiempo "
                "en que pasan los otros sentidos y el todo rojo. Verde + ámbar + rojo = ciclo."
            ],
            css="nota",
        ),
    ]
    parts.append(_strip(case, names, durations))
    return parts


def _strip(case: Case, names: CaseNames | None, durations: Mapping[str, float]) -> Html:
    """La franja del ciclo: qué luz tiene cada sentido en cada tramo (texto y color)."""
    head = [element("th", ["Sentido"], {"scope": "col"})]
    head += [
        element("th", [f"{slot.id} ({_s(durations.get(slot.id))} s)"], {"scope": "col"})
        for slot in case.slots
    ]
    body: list[Html] = []
    for group in _groups(case):
        cells = [element("th", [_group_name(group, names)], {"scope": "row"})]
        for slot in case.slots:
            label, css = _lights(case, group, slot.id)
            cells.append(element("td", [label], {"class": css}))
        body.append(element("tr", cells))
    wrapper = element(
        "table",
        [
            element("caption", ["El ciclo de izquierda a derecha: la luz de cada sentido"]),
            element("thead", [element("tr", head)]),
            element("tbody", body),
        ],
    )
    return element("div", [wrapper], {"class": "tabla"})


def _demand(request: object, context: QueryViewContext) -> list[Html]:
    data = _mapping(request)
    rows_in = _rows(data.get("demand"))
    if not rows_in:
        return [paragraph(["La solicitud no trae una demanda que se pueda mostrar."])]
    case, names = context.case, context.names
    approach_of = {m.id: m.approach_id for m in case.movements} if case is not None else {}
    approach_names = names.approaches if names is not None else {}
    class_names = names.vehicle_classes if names is not None else {}
    classes = [name for name in class_names if case is None or name in case.vehicle_classes]
    classes += [name for name in (case.vehicle_classes if case else []) if name not in classes]
    for item in rows_in:
        for name in _mapping(_mapping(item).get("composition")):
            if name not in classes:
                classes.append(name)
    period = (
        f"Periodo observado: de {_when_text(data.get('observation_start'), names)} a "
        f"{_when_text(data.get('observation_end'), names)}."
    )
    origin = _text(data.get("origin"))
    parts: list[Html] = [
        paragraph(
            [
                period,
                f" Origen de la demanda: {ORIGINS.get(origin, origin)}.",
            ]
        )
    ]
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    detail: list[list[Html | str]] = []
    for item in rows_in:
        row = _mapping(item)
        movement = _text(row.get("movement_id"))
        approach = approach_of.get(movement)
        entry = approach_names.get(approach, approach) if approach is not None else "—"
        flow = _number(row.get("flow_vph"))
        composition = _mapping(row.get("composition"))
        if flow is not None and approach is not None:
            totals[entry] = totals.get(entry, 0.0) + flow
            counts[entry] = counts.get(entry, 0) + 1
        shares: list[Html | str] = []
        for name in classes:
            share = _number(composition.get(name))
            shown = "—" if share is None or not flow else f"{share * 100:.0f} %"
            shares.append(shown)
        flow_text = _text(row.get("flow_vph")) if flow is None else f"{flow:.0f}"
        detail.append([movement, entry, flow_text, *shares])
    if totals:
        grand = sum(totals.values())
        summary_rows: list[list[Html | str]] = [
            [
                entry,
                str(counts[entry]),
                f"{value:.0f}",
                f"{value / grand * 100:.0f} %" if grand else "—",
            ]
            for entry, value in sorted(totals.items(), key=lambda kv: -kv[1])
        ]
        summary_rows.append(["Total", str(sum(counts.values())), f"{grand:.0f}", "100 %"])
        parts.append(
            table(
                "Demanda por entrada del cruce",
                ["Entrada", "Movimientos", "Vehículos por hora", "Parte del total"],
                summary_rows,
                numeric=frozenset({1, 2, 3}),
                row_headers=True,
            )
        )
    class_headers = [f"{class_names.get(name, name)} (%)" for name in classes]
    parts.append(
        table(
            "Demanda pedida, movimiento por movimiento",
            ["Movimiento", "Entrada", "Vehículos por hora", *class_headers],
            detail,
            numeric=frozenset(range(2, 3 + len(classes))),
            row_headers=True,
        )
    )
    parts.append(
        paragraph(
            [
                "Vehículos por hora: cuántos pasarían en una hora a ese ritmo. Los porcentajes "
                "dicen qué parte de esos vehículos es de cada tipo y suman 100 %. «—» quiere "
                "decir que ese movimiento no tiene vehículos en esta solicitud."
            ],
            css="nota",
        )
    )
    return parts


def _costs(response: PlanResponse) -> list[Html]:
    total = response.duration_ms.get("total")
    rows = [[STAGES.get(stage, stage), _ms(value)] for stage, value in response.duration_ms.items()]
    parts: list[Html] = []
    if total is not None:
        parts.append(
            paragraph(
                [
                    f"La computadora tardó {_ms(total)} milésimas de segundo en responder "
                    f"({total / 1000:.3f} s)".replace(".", ",", 1)
                    + ". No es dinero: es tiempo de cálculo, sin simular."
                ]
            )
        )
    parts.append(
        table(
            "Tiempo de cálculo por etapa (milésimas de segundo)",
            ["Etapa", "Milésimas de segundo"],
            rows,
            numeric=frozenset({1}),
        )
    )
    return parts


def _model(response: PlanResponse, stored: StoredQuery, context: QueryViewContext) -> Html:
    where = context.bundle_path or stored.manifest.bundle_folder
    return definition_list(
        [
            ("Nombre del modelo", code(response.model_id or stored.manifest.bundle_id)),
            ("Dónde está guardado", code(where)),
            (
                "Qué hace",
                "Lee la demanda de los movimientos y propone la duración de los tramos "
                "variables. Lo demás lo ponen las reglas del cruce.",
            ),
        ]
    )


def _technical(stored: StoredQuery, context: QueryViewContext) -> Html:
    manifest = stored.manifest
    names = context.names
    content: list[Html | str] = [
        element("summary", ["Datos técnicos, para verificar la consulta"]),
        paragraph(
            [
                "Sirven para comprobar que nada cambió después de publicar la consulta. No hace "
                "falta leerlos para entender el plan."
            ],
            css="nota",
        ),
        definition_list(
            [
                ("Caso", f"{manifest.case_id} {manifest.case_version}"),
                ("Carpeta de la consulta", code(stored.folder.name)),
                ("Paquete del modelo", code(manifest.bundle_id)),
                ("Versión de las reglas", code(manifest.rules_version)),
                ("Orden de ajuste", manifest.order_source),
                ("Plan actual usado", manifest.current_program or "—"),
                ("Publicada", _when(manifest.created_at, names)),
            ]
        ),
        bullet_list([f"{name}: {digest}" for name, digest in sorted(manifest.files.items())]),
    ]
    return element("details", content)


def render_query(
    stored: StoredQuery, moment: datetime, context: QueryViewContext | None = None
) -> str:
    """La página HTML de la consulta (ver el módulo)."""
    context = context or QueryViewContext()
    response = stored.response
    tone, label, meaning = STATES[response.status]
    names = context.names
    title = "Plan de semáforo sugerido"
    if names is not None:
        title += f": {names.intersection}"
    body: list[Html] = [
        heading(1, title),
        paragraph(
            [
                f"Consulta {response.request_id}. Publicada "
                f"{_when(stored.manifest.created_at, names)}; página generada "
                f"{_when(moment, names)}."
            ],
            css="nota",
        ),
        paragraph([status(tone, label)]),
        paragraph([meaning]),
        heading(2, "Por qué", "motivo"),
        *_reasons(response, context),
        heading(2, "En resumen", "resumen"),
        *_summary(response, context),
        paragraph([NO_DELAY], css="nota"),
        heading(2, "Tiempos sugeridos", "plan"),
        *_plan_table(response, context),
        heading(2, "Verde, ámbar y rojo de cada sentido", "sentidos"),
        *_directions(response, context),
        heading(2, "Demanda pedida", "demanda"),
        *_demand(stored.request, context),
        heading(2, "Tiempo de cálculo", "calculo"),
        *_costs(response),
        heading(2, "Modelo usado", "modelo"),
        _model(response, stored, context),
        _technical(stored, context),
        heading(2, "Palabras de esta página", "palabras"),
        definition_list(list(GLOSSARY)),
    ]
    if context.case is None:
        body.insert(
            4,
            paragraph(
                [
                    "Esta página se generó sin el caso: no puede decir qué pasa en cada tramo ni "
                    "el ámbar y el rojo de cada sentido. Para verlo, genere el informe con --case."
                ],
                css="nota",
            ),
        )
    return page(f"Consulta {response.request_id}", body)

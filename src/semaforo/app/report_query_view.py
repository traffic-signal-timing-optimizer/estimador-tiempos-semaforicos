"""Vista de la consulta: HTML estático de una consulta publicada (DEV21 F1; D1 de F0; QA30).

«Consulta presenta aceptación directa, corregida o rechazo y motivo; no muestra demora como
predicción sin corrida asociada» (diseño técnico, «Vistas y experiencia»). La página muestra:

- el estado en palabras, con símbolo y texto (el color nunca es el único indicador), y el motivo;
- la demanda pedida, tal como se leyó;
- la propuesta original del modelo y el plan final, tramo por tramo, con lo que cambió;
- los verdes y el ciclo del plan final;
- el costo de cada etapa;
- de dónde salió: el paquete, las reglas, el plan vigente y las huellas.

**Nunca** muestra una demora, una cola ni otra cifra de tráfico: una consulta no se simula. Lo dice
con un texto fijo. Una solicitud que no cumplía su contrato se muestra igual: lo que se pueda leer
de ella, escapado.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import cast

from semaforo.app.html_page import (
    Html,
    Tone,
    bullet_list,
    code,
    definition_list,
    heading,
    page,
    paragraph,
    status,
    table,
)
from semaforo.estimacion.response import PlanResponse, ResponseStatus
from semaforo.estimacion.store import StoredQuery

__all__ = ["NO_DELAY", "STATES", "render_query"]

STATES: dict[ResponseStatus, tuple[Tone, str, str]] = {
    "accepted": (
        "ok",
        "Aceptada tal cual",
        "La propuesta del modelo cumple todas las reglas del caso: se entrega sin cambios.",
    ),
    "corrected": (
        "warn",
        "Corregida",
        "La propuesta del modelo no cumplía alguna regla del caso: las reglas la ajustaron y se "
        "entrega el plan corregido. Abajo se ve qué cambió.",
    ),
    "rejected": (
        "bad",
        "Rechazada",
        "Las reglas no pudieron dejar un plan válido, o el plan propuesto no conviene frente al "
        "plan vigente: no se entrega plan.",
    ),
    "invalid_input": (
        "bad",
        "Solicitud inválida",
        "La solicitud no cumple su formato: no se consultó al modelo.",
    ),
    "out_of_domain": (
        "bad",
        "Fuera del dominio",
        "La demanda está fuera de lo que el caso admite: no se consultó al modelo.",
    ),
    "failed": (
        "bad",
        "Falló el modelo",
        "El modelo no pudo proponer un plan: no se entrega plan.",
    ),
}
SAME_S = 0.05
"""Un cambio menor que este (s) se muestra como «igual»: el plan final se redondea a 1 s."""
NO_DELAY = (
    "Esta página no muestra demora, cola ni detenciones: una consulta no se simula. Esas cifras "
    "solo se conocen corriendo el plan en SUMO (evaluate run)."
)
STAGES = {
    "request": "Leer la solicitud",
    "domain": "Comprobar el dominio",
    "predict": "Proponer (modelo)",
    "correct": "Corregir (reglas)",
    "compare": "Comparar con el plan vigente",
    "total": "Total",
}


def _n(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _mapping(value: object) -> Mapping[str, object]:
    return cast("Mapping[str, object]", value) if isinstance(value, Mapping) else {}


def _rows(value: object) -> Sequence[object]:
    return cast("Sequence[object]", value) if isinstance(value, list) else []


def _text(value: object) -> str:
    return "—" if value is None else str(value)


def _demand(request: object) -> Html:
    rows: list[list[Html | str]] = []
    for item in _rows(_mapping(request).get("demand")):
        row = _mapping(item)
        composition = _mapping(row.get("composition"))
        mix = ", ".join(f"{k} {_text(v)}" for k, v in sorted(composition.items())) or "—"
        rows.append([_text(row.get("movement_id")), _text(row.get("flow_vph")), mix])
    if not rows:
        return paragraph(["La solicitud no trae una demanda que se pueda mostrar."])
    return table(
        "Demanda pedida, por movimiento",
        ["Movimiento", "Flujo (veh/h)", "Composición"],
        rows,
        numeric=frozenset({1}),
        row_headers=True,
    )


def _plan(response: PlanResponse) -> list[Html]:
    original = response.original_variable_durations_s or {}
    final = response.plan.slot_durations_s if response.plan is not None else {}
    names = sorted(set(original) | set(final), key=lambda s: (len(s), s))
    if not names:
        return [paragraph(["No hay propuesta ni plan: la consulta no llegó a proponer."])]
    rows: list[list[Html | str]] = []
    for name in names:
        before = original.get(name)
        after = final.get(name)
        if before is None:
            change = "fijo" if after is not None else "—"
        elif after is None:
            change = "sin plan final"
        else:
            change = "igual" if abs(after - before) < SAME_S else f"{after - before:+.1f}"
        rows.append([name, _n(before), _n(after), change])
    parts = [
        table(
            "Propuesta del modelo y plan final, por tramo (s)",
            ["Tramo", "Propuesta original", "Plan final", "Cambio"],
            rows,
            numeric=frozenset({1, 2, 3}),
            row_headers=True,
        ),
        paragraph(
            [
                "La propuesta original solo trae los tramos variables; los fijos (ámbar y todo "
                "rojo) los pone el caso."
            ]
        ),
    ]
    if response.plan is not None:
        parts.append(
            table(
                "Verdes del plan final (s)",
                ["Grupo", "Verde"],
                [[group, _n(value)] for group, value in sorted(response.plan.greens_s.items())],
                numeric=frozenset({1}),
                row_headers=True,
            )
        )
        parts.append(paragraph([f"Ciclo del plan final: {_n(response.plan.cycle_s)} s."]))
    return parts


def _reasons(response: PlanResponse) -> Html:
    if not response.errors:
        return paragraph(["Sin avisos ni reglas incumplidas."])
    return table(
        "Motivos y avisos",
        ["Código", "Campo", "Mensaje"],
        [[e.code, e.field or "—", e.message] for e in response.errors],
    )


def _costs(response: PlanResponse) -> Html:
    rows = [
        [STAGES.get(stage, stage), f"{value:.3f}"] for stage, value in response.duration_ms.items()
    ]
    return table("Costo de la consulta (ms)", ["Etapa", "Tiempo"], rows, numeric=frozenset({1}))


def render_query(stored: StoredQuery, moment: datetime) -> str:
    """La página HTML de la consulta (ver el módulo)."""
    response, manifest = stored.response, stored.manifest
    tone, label, meaning = STATES[response.status]
    origin = _text(_mapping(stored.request).get("origin"))
    origin_text = {"synthetic": "sintético", "field": "de campo"}.get(origin, origin)
    body: list[Html] = [
        heading(1, f"Consulta {response.request_id}"),
        paragraph([status(tone, label)]),
        paragraph([meaning]),
        definition_list(
            [
                ("Caso", f"{response.case_id} {response.case_version}"),
                ("Modelo", response.model_id or "—"),
                ("Origen de la demanda", origin_text),
                ("Publicada", f"{manifest.created_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC"),
                ("Página generada", f"{moment.astimezone(UTC):%Y-%m-%d %H:%M} UTC"),
            ]
        ),
        paragraph([NO_DELAY], css="nota"),
        heading(2, "Motivo", "motivo"),
        _reasons(response),
        heading(2, "Demanda", "demanda"),
        _demand(stored.request),
        heading(2, "Plan", "plan"),
        *_plan(response),
        heading(2, "Costo", "costo"),
        _costs(response),
        heading(2, "Procedencia", "procedencia"),
        definition_list(
            [
                ("Carpeta", code(stored.folder.name)),
                ("Paquete", code(manifest.bundle_id)),
                ("Versión de las reglas", code(manifest.rules_version)),
                ("Orden de ajuste", manifest.order_source),
                ("Plan vigente", manifest.current_program or "—"),
            ]
        ),
        bullet_list([f"{name}: {digest}" for name, digest in sorted(manifest.files.items())]),
    ]
    return page(f"Consulta {response.request_id}", body)

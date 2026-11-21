"""Vista de la construcción: HTML estático de ``collect_build`` (DEV21 F1; D1 de F0; QA30).

Una sección por fase, en el orden en que se construye. Cada fase dice en palabras si está hecha,
si falta o si tiene problemas; cada carpeta lleva su verificación con símbolo y texto, sus insumos y
su estado propio. Todo texto se escapa (``html_page``).
"""

from datetime import UTC, datetime

from semaforo.app.html_page import (
    Html,
    Tone,
    bullet_list,
    code,
    definition_list,
    heading,
    join,
    page,
    paragraph,
    status,
    table,
)
from semaforo.app.report_build import BuildFolder, BuildPhase
from semaforo.dominio.case import Case

__all__ = ["phase_state", "render_build"]

OWN_STATES = {
    "draft": "borrador",
    "frozen": "congelado",
    "accepted": "aceptada",
    "corrected": "corregida",
    "rejected": "rechazada",
    "invalid_input": "solicitud inválida",
    "out_of_domain": "fuera del dominio",
    "failed": "falló",
    "selected": "con referencia",
    "no_reference": "sin referencia",
}


def phase_state(phase: BuildPhase) -> tuple[Tone, str]:
    """Cómo está la fase, en palabras.

    Hecha si al menos una carpeta se verifica; con aviso si además hay alguna que no (por ejemplo,
    un paquete anterior incompatible con el caso vigente); sin terminar si ninguna se verifica.
    """
    if not phase.folders:
        return "none", "Todavía no hay nada publicado"
    total = len(phase.folders)
    bad = sum(not f.verified for f in phase.folders)
    published = "1 carpeta publicada" if total == 1 else f"{total} carpetas publicadas"
    if not bad:
        return "ok", f"Hecha: {published}, " + ("verificada" if total == 1 else "todas verificadas")
    failed = "1 no se pudo verificar" if bad == 1 else f"{bad} no se pudieron verificar"
    if bad == total:
        return "bad", f"Sin terminar: {published} y ninguna se pudo verificar"
    return "warn", f"Hecha, con aviso: {published}; {failed} con el código vigente"


def _check(folder: BuildFolder) -> Html:
    if folder.verified:
        return status("ok", "Verificada")
    if folder.problem_code == "MODEL_INCOMPATIBLE":
        return join([status("warn", "Incompatible con el caso vigente"), " ", folder.problem or ""])
    return join(
        [status("bad", f"No verificada ({folder.problem_code})"), " ", folder.problem or ""]
    )


def _inputs(folder: BuildFolder) -> Html:
    if not folder.inputs:
        return join(["—"])
    return bullet_list([join([f"{key}: ", code(value)]) for key, value in folder.inputs])


def _phase(phase: BuildPhase) -> list[Html]:
    tone, label = phase_state(phase)
    parts = [
        heading(2, phase.title, phase.key),
        paragraph([phase.meaning]),
        paragraph([status(tone, label)]),
    ]
    if phase.folders:
        rows: list[list[Html | str]] = [
            [
                code(f.name),
                f.created_at or "—",
                OWN_STATES.get(f.own_status, f.own_status) if f.own_status else "—",
                _check(f),
                _inputs(f),
            ]
            for f in phase.folders
        ]
        parts.append(
            table(
                f"{phase.title}: carpetas publicadas en {phase.family}",
                ["Carpeta", "Publicada", "Estado propio", "Verificación", "Insumos"],
                rows,
                row_headers=True,
            )
        )
    return parts


def render_build(case: Case, phases: list[BuildPhase], moment: datetime) -> str:
    """La página HTML de la construcción (ver el módulo)."""
    rows: list[list[Html | str]] = [[phase.title, status(*phase_state(phase))] for phase in phases]
    body: list[Html] = [
        heading(1, f"Construcción del modelo: {case.case_id}"),
        definition_list(
            [
                ("Caso", f"{case.case_id} {case.case_version}"),
                ("Página generada", f"{moment.astimezone(UTC):%Y-%m-%d %H:%M} UTC"),
            ]
        ),
        paragraph(
            [
                "Cada fase se construye con lo publicado en la anterior. Una carpeta «verificada» "
                "se abrió con su lector oficial y sus huellas coinciden. Una que no se pudo "
                "verificar no se esconde: aparece con su motivo."
            ]
        ),
        table("Resumen por fase", ["Fase", "Estado"], rows, row_headers=True),
    ]
    for phase in phases:
        body.extend(_phase(phase))
    return page(f"Construcción {case.case_id}", body)

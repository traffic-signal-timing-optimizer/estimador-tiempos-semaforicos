"""El comando ``evaluate report`` (DEV20 F2; HU13; QA28 y QA30).

``report_comparison`` lee una comparación publicada (verificada) y publica su informe HTML en
``<datos>/reportes/comparaciones/<caso>/<AAAAMMDDTHHMMSSZ>_<huella8>/``: ``informe.html`` y un
``manifiesto.json`` con la huella del informe y la de la comparación de la que sale.

El informe muestra **todo**, también lo que no favorece al modelo: los planes y por qué una
alternativa no aplica, la cohorte (pedidos, terminados, sin terminar, no insertados), las corridas
que fallaron, las diferencias con su intervalo y sus denominadores, el desglose por acceso, el error
de los verdes y los costos. Todo texto se escapa (``html_page``).

DEV21 F1 (vista Resultados, D1 de F0): el informe empieza con su estado en palabras y agrega la
**cobertura de las consultas** (I10: factibilidad antes y después de corregir, y cobertura, con sus
denominadores) y una sección de **limitaciones** que sale de los propios datos (tipo de
comparación, origen de la evidencia, alternativas que no aplican, fallos y semillas censuradas).
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from semaforo.app.evaluate_commands import StoredComparison, read_comparison
from semaforo.app.html_page import (
    Html,
    bullet_list,
    definition_list,
    heading,
    page,
    paragraph,
    status,
    table,
)
from semaforo.dominio.base_model import FrozenModel
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.estimacion.store import read_query
from semaforo.evaluacion.compare import TOTAL, UNITS, PairedSummary
from semaforo.evaluacion.comparison_store import COMPARISONS
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.trazabilidad.fs import publish_files
from semaforo.trazabilidad.hashing import sha256_bytes
from semaforo.trazabilidad.paths import SAFE_FOLDER
from semaforo.trazabilidad.store import utc_now

__all__ = [
    "REPORTS",
    "ReportManifest",
    "query_coverage",
    "render_comparison",
    "report_comparison",
]

REPORTS = "reportes/comparaciones"
REPORT_FILE = "informe.html"
MANIFEST_FILE = "manifiesto.json"
NAMES = {
    "model": "estimador",
    "median": "mediana",
    "xgboost": "XGBoost (exploratorio)",
    "current_plan": "plan vigente",
    "webster": "Webster",
    "search": "búsqueda de referencia",
}
METRIC_NAMES = {"delay": "demora", "queue": "cola", "stops": "detenciones"}
VERDICT_NAMES = {
    "a_lower": "gana A",
    "b_lower": "gana B",
    "equal": "iguales",
    "undetermined": "no se sabe",
    "not_comparable": "falta un lado",
}


class ReportManifest(FrozenModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    created_at: datetime
    case_id: str
    experiment_id: str
    comparison_folder: str
    comparison_content_id: str
    files: dict[str, str]


def _n(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _name(alternative: str, stored: StoredComparison) -> str:
    if alternative == "model" and any("mediana" in note for note in stored.content.notes):
        return "estimador (= mediana)"
    return NAMES.get(alternative, alternative)


def _plans(stored: StoredComparison) -> Html:
    rows: list[list[str]] = []
    for plan in stored.content.plans:
        cycle = None if plan.plan_s is None else sum(plan.plan_s.values())
        rows.append(
            [
                plan.scenario_id,
                plan.family_id,
                _name(plan.alternative, stored),
                "sí" if plan.applicable else "no",
                _n(cycle, 0),
                plan.plan_key or "—",
                plan.reason or (plan.source_id or ""),
            ]
        )
    return table(
        "Plan de cada alternativa (un plan que no aplica lleva su motivo)",
        ["Escenario", "Familia", "Alternativa", "Aplica", "Ciclo (s)", "Plan", "Motivo u origen"],
        rows,
        numeric=frozenset({4}),
    )


def _cohort(stored: StoredComparison) -> Html:
    runs = {(r.scenario_id, r.plan_key, r.seed): r for r in stored.content.runs}
    totals: dict[str, list[int]] = {}
    for row in stored.content.rows:
        if not row.applicable:
            continue
        counts = totals.setdefault(row.alternative, [0, 0, 0, 0, 0, 0, 0, 0])
        counts[0] += 1
        run = None if row.plan_key is None else runs.get((row.scenario_id, row.plan_key, row.seed))
        if run is None or not run.measured:
            counts[1] += 1
            continue
        counts[2] += run.requested or 0
        counts[3] += run.finished or 0
        counts[4] += run.unfinished or 0
        counts[5] += run.not_inserted or 0
        delay = run.measures.get("delay", {}).get(TOTAL)
        counts[6] += int(delay is not None and delay.status == "censored")
        counts[7] += int(run.incident_class not in {None, "clean"})
    rows = [
        [_name(alternative, stored), *(str(v) for v in values)]
        for alternative, values in sorted(totals.items())
    ]
    return table(
        "Cohorte por alternativa, sumando escenarios y semillas (QA25)",
        [
            "Alternativa",
            "Semillas",
            "Sin medir (fallo o falta)",
            "Pedidos",
            "Terminados",
            "Sin terminar",
            "No insertados",
            "Semillas censuradas",
            "Semillas con incidentes (colapso, choque o atasco)",
        ],
        rows,
        numeric=frozenset(range(1, 9)),
        row_headers=True,
    )


def _summary_row(summary: PairedSummary, stored: StoredComparison) -> list[str]:
    verdicts = ", ".join(f"{VERDICT_NAMES[k]} {v}" for k, v in summary.verdicts.items() if v)
    return [
        f"{_name(summary.alternative_a, stored)} - {_name(summary.alternative_b, stored)}",
        METRIC_NAMES[summary.metric],
        summary.unit,
        _n(summary.mean_difference),
        f"{_n(summary.low)} a {_n(summary.high)}",
        str(summary.families),
        f"{summary.with_value} de {summary.pairs}",
        str(summary.missing),
        str(summary.censored),
        verdicts,
    ]


SUMMARY_HEADERS = [
    "A - B",
    "Métrica",
    "Unidad",
    "Diferencia media",
    "Intervalo",
    "Familias",
    "Pares con valor",
    "Faltan",
    "Censurados",
    "Veredictos por semilla",
]


def _summaries(stored: StoredComparison) -> list[Html]:
    content = stored.content
    total = [s for s in content.summaries if s.scope == TOTAL]
    parts = [
        paragraph(
            [
                "Una diferencia negativa significa que A tiene menos que B (mejor). Primero se "
                "promedian las semillas de cada escenario, después los escenarios de cada familia "
                "y al final las familias, todas con el mismo peso. El intervalo del "
                f"{content.level:.0%} sale de remuestrear familias {content.replicates} veces "
                f"(semilla {content.bootstrap_seed}). Es informativo: no decide nada."
            ]
        ),
        table(
            "Diferencias en el total",
            SUMMARY_HEADERS,
            [_summary_row(s, stored) for s in total],
            numeric=frozenset({3, 5, 7, 8}),
        ),
    ]
    by_access = [s for s in content.summaries if s.scope != TOTAL and s.metric == "delay"]
    if by_access:
        parts.append(
            table(
                "Demora por acceso (QA27)",
                ["Acceso", *SUMMARY_HEADERS],
                [[s.scope, *_summary_row(s, stored)] for s in by_access],
                numeric=frozenset({4, 6, 8, 9}),
            )
        )
    return parts


def _plan_error(stored: StoredComparison) -> Html:
    rows: list[list[str]] = []
    for alternative, stages in sorted(stored.content.plan_error.items()):
        for stage in ("before", "after"):
            summary = stages[stage]
            greens = ", ".join(f"{k} {_n(v, 1)}" for k, v in summary.green_mae_s.items())
            rows.append(
                [
                    _name(alternative, stored),
                    "antes de corregir" if stage == "before" else "después de corregir",
                    f"{summary.evaluated} de {summary.pairs}",
                    _n(summary.cycle_mae_s, 1),
                    greens,
                ]
            )
    return table(
        "Error de los verdes frente a la etiqueta de búsqueda (I13, segundos)",
        ["Alternativa", "Momento", "Escenarios evaluados", "MAE del ciclo", "MAE de cada verde"],
        rows,
        numeric=frozenset({3}),
    )


def _costs(stored: StoredComparison) -> list[Html]:
    costs = stored.costs
    initial = [
        [
            _name(c.alternative, stored),
            str(c.simulations),
            _n(c.wall_s, 1) + (" (estimado)" if c.estimated else ""),
            c.note,
        ]
        for c in costs.initial
    ]
    evaluation = [
        [_name(c.alternative, stored), str(c.simulations), _n(c.wall_s, 1), c.note]
        for c in costs.evaluation
    ]
    queries = [
        [
            _name(alternative, stored),
            _n(costs.query_cold_s[alternative], 3),
            _n(costs.query_warm_median_s.get(alternative), 3),
        ]
        for alternative in sorted(costs.query_cold_s)
    ]
    headers = ["Alternativa", "Simulaciones", "Tiempo (s)", "Qué incluye"]
    return [
        table("Costo inicial (I14)", headers, initial, numeric=frozenset({1, 2})),
        table(
            "Costo por consulta (I14, segundos)",
            [
                "Alternativa",
                "En frío: abrir el paquete y responder",
                "En caliente: mediana con el paquete abierto",
            ],
            queries,
            numeric=frozenset({1, 2}),
        ),
        table("Costo de evaluación en SUMO (I14)", headers, evaluation, numeric=frozenset({1, 2})),
    ]


def _failures(stored: StoredComparison) -> Html:
    failed = [r for r in stored.content.rows if r.applicable and r.run_status != "succeeded"]
    if not failed:
        return paragraph(["Ninguna corrida falló ni falta."])
    return table(
        "Corridas que fallaron o faltan (no se reemplazan)",
        ["Escenario", "Alternativa", "Semilla", "Estado"],
        [
            [r.scenario_id, _name(r.alternative, stored), str(r.seed), r.run_status or "—"]
            for r in failed
        ],
    )


Coverage = Mapping[str, Counter[str]]
"""Por alternativa (estimador, XGBoost): cuántas consultas hubo en cada estado."""
UNREADABLE = "unreadable"
PRODUCED = ("accepted", "corrected", "rejected")
INADMISSIBLE = ("invalid_input", "out_of_domain")


def query_coverage(workspace: Path, stored: StoredComparison) -> dict[str, Counter[str]]:
    """El estado de cada consulta de la comparación, por alternativa (I10).

    Una consulta que no se puede leer cuenta como ``unreadable``: no se calla.
    """
    alternative_of = {
        plan.source_id: plan.alternative
        for plan in stored.content.plans
        if plan.source_id is not None and plan.alternative in {"model", "xgboost", "median"}
    }
    found: dict[str, Counter[str]] = {}
    for request_id, folder in sorted(stored.trace.queries.items()):
        alternative = alternative_of.get(request_id)
        if alternative is None:
            continue
        counter = found.setdefault(alternative, Counter())
        try:
            counter[read_query(workspace / folder).response.status] += 1
        except (DomainError, OSError):
            counter[UNREADABLE] += 1
    return found


def _ratio(numerator: int, denominator: int) -> str:
    return "—" if denominator == 0 else f"{numerator} de {denominator}"


def _coverage(coverage: Coverage, stored: StoredComparison) -> list[Html]:
    if not coverage:
        return [paragraph(["Esta comparación no tiene consultas al modelo."])]
    rows: list[list[str]] = []
    for alternative, counts in sorted(coverage.items()):
        produced = sum(counts[s] for s in PRODUCED)
        valid = counts["accepted"] + counts["corrected"]
        requests = sum(counts.values())
        inadmissible = sum(counts[s] for s in INADMISSIBLE)
        rows.append(
            [
                _name(alternative, stored),
                str(requests),
                str(counts["accepted"]),
                str(counts["corrected"]),
                str(counts["rejected"]),
                str(inadmissible),
                str(counts["failed"]),
                str(counts[UNREADABLE]),
                _ratio(counts["accepted"], produced),
                _ratio(valid, produced),
                _ratio(valid, requests - inadmissible),
            ]
        )
    return [
        table(
            "Cobertura de las consultas (I10)",
            [
                "Alternativa",
                "Consultas",
                "Aceptadas tal cual",
                "Corregidas",
                "Rechazadas",
                "Inválidas o fuera del dominio",
                "Fallos del modelo",
                "No se pudieron leer",
                "Factibles tal como salieron",
                "Válidas después de corregir",
                "Cobertura",
            ],
            rows,
            numeric=frozenset(range(1, 11)),
        ),
        paragraph(
            [
                "Factibles tal como salieron = aceptadas / propuestas producidas. Válidas después "
                "de corregir = aceptadas y corregidas / propuestas producidas. Cobertura = planes "
                "válidos / consultas admisibles (las que no son inválidas ni fuera del dominio)."
            ],
            css="nota",
        ),
    ]


def _limitations(stored: StoredComparison) -> Html:
    content = stored.content
    items: list[str] = []
    if content.kind == "development":
        items.append(
            "Es una comparación de desarrollo: usa escenarios que ya sirvieron para elegir el "
            "modelo. No es la prueba final y no responde la pregunta de la tesis."
        )
    if content.evidence_origin == "synthetic":
        items.append("Los datos son sintéticos: ninguna cifra es observada en el cruce.")
    families = len({row.family_id for row in content.rows})
    items.append(
        f"La incertidumbre se mide con {families} familia(s) de escenarios: con pocas familias, "
        "el intervalo es amplio y solo informa."
    )
    not_applicable: dict[str, int] = {}
    for plan in content.plans:
        if not plan.applicable:
            not_applicable[plan.alternative] = not_applicable.get(plan.alternative, 0) + 1
    scenarios = len({plan.scenario_id for plan in content.plans})
    for alternative, count in sorted(not_applicable.items()):
        items.append(
            f"{_name(alternative, stored).capitalize()} no aplica en {count} de {scenarios} "
            "escenario(s): no se compara donde no aplica."
        )
    failed = sum(1 for r in content.rows if r.applicable and r.run_status != "succeeded")
    if failed:
        items.append(f"{failed} corrida(s) fallaron o faltan: no se reemplazan.")
    censored = sum(1 for r in content.runs if (r.unfinished or 0) > 0)
    if censored:
        items.append(
            f"{censored} semilla(s) quedaron con vehículos sin terminar: cuentan con su cota "
            "inferior (censuradas), no con la media de los que terminaron."
        )
    return bullet_list(items)


def _state(stored: StoredComparison) -> Html:
    content = stored.content
    failed = sum(1 for r in content.rows if r.applicable and r.run_status != "succeeded")
    kind = "de desarrollo (no es la prueba final)" if content.kind == "development" else "final"
    if failed:
        label = f"Comparación {kind}, con {failed} corrida(s) fallida(s) o faltante(s)"
        return paragraph([status("warn", label)])
    return paragraph([status("ok", f"Comparación {kind}: todas las corridas terminaron")])


def render_comparison(
    stored: StoredComparison, moment: datetime, coverage: Coverage | None = None
) -> str:
    """El informe HTML de una comparación (ver el módulo).

    ``coverage`` (I10) la calcula ``query_coverage``; sin ella, la sección lo dice.
    """
    content, manifest = stored.content, stored.manifest
    coverage_part = (
        [paragraph(["La cobertura de las consultas no se calculó para este informe."])]
        if coverage is None
        else _coverage(coverage, stored)
    )
    body: Sequence[Html] = [
        heading(1, f"Comparación de alternativas: {content.experiment_id}"),
        _state(stored),
        definition_list(
            [
                ("Caso", f"{content.case_id} {content.case_version}"),
                ("Tipo", "desarrollo" if content.kind == "development" else "final"),
                (
                    "Origen de la evidencia",
                    "sintético" if content.evidence_origin == "synthetic" else "campo",
                ),
                ("Protocolo", content.protocol_id),
                ("Semillas", ", ".join(str(s) for s in content.seeds)),
                ("Huella del resultado", manifest.content_id),
                ("SUMO", manifest.sumo_version),
                ("Informe generado", f"{moment:%Y-%m-%d %H:%M} UTC"),
            ]
        ),
        paragraph([content.description]),
        bullet_list(content.notes),
        heading(2, "Planes", "planes"),
        _plans(stored),
        heading(2, "Cohorte y corridas", "cohorte"),
        _cohort(stored),
        _failures(stored),
        heading(2, "Diferencias", "diferencias"),
        *_summaries(stored),
        heading(2, "Error de los verdes", "error"),
        _plan_error(stored),
        heading(2, "Cobertura de las consultas", "cobertura"),
        *coverage_part,
        heading(2, "Costos", "costos"),
        *_costs(stored),
        heading(2, "Limitaciones", "limitaciones"),
        _limitations(stored),
        paragraph(
            [
                "Unidades: demora en "
                + UNITS["delay"]
                + ", cola en "
                + UNITS["queue"]
                + ", detenciones en "
                + UNITS["stops"]
                + "."
            ]
        ),
    ]
    return page(f"Comparación {content.experiment_id}", body)


@dataclass(frozen=True)
class ReportResult:
    folder: Path
    manifest: ReportManifest


def report_comparison(
    workspace: Path, comparison: Path, now: datetime | None = None
) -> ReportResult:
    """Publica el informe de la comparación de ``comparison``.

    Raises:
        TrazabilidadError o EvaluacionError: lo de ``read_comparison``; PATH_NOT_ALLOWED si la
            comparación no está publicada en ``derivados/comparaciones``; RUN_EXISTS si la carpeta
            de destino ya existe.
    """
    published = (workspace / COMPARISONS).resolve()
    if not comparison.resolve().is_relative_to(published):
        # Hallazgo S2 de DEV20 F5: el informe es de una comparación publicada, no de una carpeta
        # cualquiera con las huellas en orden.
        raise EvaluacionError(
            ErrorCode.PATH_NOT_ALLOWED,
            f"la comparación debe estar publicada en {COMPARISONS}",
            "comparison",
        )
    stored = read_comparison(comparison)
    case_id = stored.manifest.case_id
    if SAFE_FOLDER.fullmatch(case_id) is None:
        raise EvaluacionError(ErrorCode.PATH_NOT_ALLOWED, "el caso no sirve como nombre de carpeta")
    moment = (utc_now() if now is None else now).astimezone(UTC)
    html = render_comparison(stored, moment, query_coverage(workspace, stored)).encode("utf-8")
    relative = comparison.resolve().relative_to(workspace.resolve()).as_posix()
    manifest = ReportManifest(
        created_at=moment,
        case_id=case_id,
        experiment_id=stored.manifest.experiment_id,
        comparison_folder=relative,
        comparison_content_id=stored.manifest.content_id,
        files={REPORT_FILE: sha256_bytes(html)},
    )
    final = (
        workspace / REPORTS / case_id / f"{moment:%Y%m%dT%H%M%SZ}_{stored.manifest.content_id[:8]}"
    )
    try:
        publish_files(
            final,
            {
                REPORT_FILE: html,
                MANIFEST_FILE: (manifest.model_dump_json(indent=2) + "\n").encode("utf-8"),
            },
        )
    except FileExistsError as error:
        raise EvaluacionError(
            ErrorCode.RUN_EXISTS, "ya hay un informe publicado en esa carpeta", "folder"
        ) from error
    return ReportResult(folder=final, manifest=manifest)

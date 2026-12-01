"""Comparaciones publicadas y corridas de desarrollo como filas de la base (DEV20 F4; D10, A).

``comparison_unit`` lee una carpeta de ``datos/derivados/comparaciones/<caso>/`` con su lector
oficial (``read_comparison``: huellas y modelos) y da:

- ``evaluacion.experimentos``: una fila por carpeta, con su tipo (``development`` o ``final``), la
  huella del archivo del experimento y la del resultado (la misma en cada repetición);
- ``evaluacion.comparaciones``: una fila por escenario, alternativa y semilla, con la corrida que la
  mide, su plan, de dónde salió (consulta, etiqueta o texto) y las huellas de demanda y red;
- ``evaluacion.diferencias``: las diferencias pareadas del total;
- ``evaluacion.indicadores``: I11 (demora), I12 (demora frente a la búsqueda) e I15 (cola y
  detenciones) por par, métrica y alcance, con su intervalo; e I13 (error de los verdes, antes y
  después de corregir);
- ``evaluacion.costos``: inicial, por consulta y de evaluación, por alternativa (I14).

Espera a que estén cargadas sus corridas, sus consultas, sus etiquetas, su protocolo y sus
escenarios: una comparación no se carga a medias.

``comparison_runs`` y ``selection_runs`` dicen a qué etapa pertenece cada corrida que una
comparación (``development_comparison``, o ``final`` en la prueba final de DEV26) o la validación
de DEV16 (``model_validation``, E3 de DEV16 F4) usaron, con su protocolo, su semilla y su plan,
como la traza de una búsqueda.

Un experimento **final** nombra además su partición y la selección que eligió su modelo (regla
``final_completo`` de la tabla): salen del contrato del paquete del modelo (partición y
entrenamiento) y de la única selección publicada cuyo ganador es de ese entrenamiento.
"""

from collections.abc import Mapping
from pathlib import Path

from semaforo.aprendizaje.bundle import MODEL_MANIFEST_FILE, BundleManifest, ModelManifest
from semaforo.aprendizaje.model_selection import SELECTIONS, plan_key, read_selection
from semaforo.bd.carga import identidad
from semaforo.bd.carga.corridas import SearchRun, entorno_row
from semaforo.bd.carga.modelo import DATA_ROOT, CargaError, FileRecord, Row, Unit, read_file
from semaforo.bd.carga.planes import add_plan
from semaforo.dominio.case import Case
from semaforo.dominio.errors import ErrorCode
from semaforo.estimacion.store import StoredQuery, read_query
from semaforo.evaluacion.compare import TOTAL, PairedSummary
from semaforo.evaluacion.comparison_store import (
    CONTENT_FILE,
    COSTS_FILE,
    MANIFEST_FILE,
    TRACE_FILE,
    StoredComparison,
    read_comparison,
)
from semaforo.evaluacion.plan_error import PlanErrorSummary

__all__ = [
    "FINAL_STAGE",
    "MODEL_VALIDATION",
    "STAGE",
    "comparison_runs",
    "comparison_unit",
    "experiment_id_of",
    "indicator_of",
    "selection_runs",
]

STAGE = "development_comparison"
FINAL_STAGE = "final"
BUNDLE_MANIFEST = "manifiesto.json"
MODEL_VALIDATION = "model_validation"
QUERY_ALTERNATIVES = frozenset({"model", "xgboost", "median"})
COST_TYPES = {"model": "training", "xgboost": "training", "median": "training", "search": "search"}


def experiment_id_of(stored: StoredComparison) -> str:
    """Identificador del experimento en la base: su código y su carpeta (una por publicación)."""
    return f"{stored.manifest.experiment_id}/{stored.folder.name}"


def comparison_runs(workspace: Path, folder: str) -> dict[str, SearchRun]:
    """Cada corrida de la comparación con su etapa, protocolo, semilla y plan."""
    stored = read_comparison(workspace / folder)
    content = stored.content
    plans = {
        (plan.scenario_id, plan.plan_key): plan.plan_s
        for plan in content.plans
        if plan.plan_key is not None and plan.plan_s is not None
    }
    found: dict[str, SearchRun] = {}
    for run in stored.trace.runs:
        if run.run_id is None:
            continue
        durations = plans.get((run.scenario_id, run.plan_key))
        if durations is None:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA,
                f"la corrida {run.run_id} es de un plan que la comparación no tiene",
                folder,
            )
        found[run.run_id] = SearchRun(
            search_id=experiment_id_of(stored),
            stage=FINAL_STAGE if content.kind == "final" else STAGE,
            protocol_id=content.protocol_id,
            seed=run.seed,
            durations_s=durations,
        )
    return found


def selection_runs(workspace: Path, folder: str) -> dict[str, SearchRun]:
    """Las corridas de la validación del modelo de una selección de DEV16 (E3 de DEV16 F4)."""
    selection = read_selection(workspace / folder).selection
    plans = {
        (p.scenario_id, plan_key(p.final_s)): p.final_s
        for p in selection.proposals
        if p.final_s is not None
    }
    found: dict[str, SearchRun] = {}
    for record in selection.seed_records:
        if record.run_id is None:
            continue
        durations = plans.get((record.scenario_id, record.plan_key))
        if durations is None:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA,
                f"la corrida {record.run_id} es de un plan que la selección no propuso",
                folder,
            )
        found[record.run_id] = SearchRun(
            search_id=selection.selection_id,
            stage=MODEL_VALIDATION,
            protocol_id=selection.protocol_id,
            seed=record.seed,
            durations_s=durations,
        )
    return found


def indicator_of(summary: PairedSummary) -> str:
    """El indicador de la tesis (TB2) de un resumen: I11 demora, I12 frente a la búsqueda, I15."""
    if summary.metric != "delay":
        return "I15"
    return "I12" if "search" in (summary.alternative_a, summary.alternative_b) else "I11"


def _summary_row(experiment: str, summary: PairedSummary, version: str) -> Row:
    indicator = indicator_of(summary)
    return {
        "indicador_id": (
            f"{experiment}|{indicator}|{summary.alternative_a}|{summary.alternative_b}|"
            f"{summary.metric}|{summary.scope}"
        ),
        "experimento_id": experiment,
        "indicador": indicator,
        "metrica": f"diferencia de {summary.metric}",
        "alternativa_a": summary.alternative_a,
        "alternativa_b": summary.alternative_b,
        "alcance": summary.scope,
        "valor": summary.mean_difference,
        "unidad": summary.unit,
        "numerador": summary.with_value,
        "denominador": summary.pairs,
        "faltantes": summary.missing,
        "ic_nivel": summary.level,
        "ic_inferior": summary.low,
        "ic_superior": summary.high,
        "remuestreos": summary.replicates,
        "semilla_remuestreo": summary.seed,
        "agregacion": summary.aggregation,
        "version_calculo": version,
    }


def _error_rows(
    experiment: str, alternative: str, stage: str, summary: PlanErrorSummary, version: str
) -> list[Row]:
    scopes: dict[str, float | None] = {"ciclo": summary.cycle_mae_s, **summary.green_mae_s}
    moment = "antes de corregir" if stage == "before" else "después de corregir"
    return [
        {
            "indicador_id": f"{experiment}|I13|{alternative}|search|{stage}|{scope}",
            "experimento_id": experiment,
            "indicador": "I13",
            "metrica": f"error absoluto medio, {moment}",
            "alternativa_a": alternative,
            "alternativa_b": "search",
            "alcance": scope,
            "valor": value,
            "unidad": "s",
            "numerador": summary.evaluated,
            "denominador": summary.pairs,
            "faltantes": summary.missing_prediction + summary.missing_reference,
            "ic_nivel": None,
            "ic_inferior": None,
            "ic_superior": None,
            "remuestreos": None,
            "semilla_remuestreo": None,
            "agregacion": "media simple de los escenarios con predicción y referencia",
            "version_calculo": version,
        }
        for scope, value in scopes.items()
    ]


def _files(workspace: Path, stored: StoredComparison, folder: str) -> dict[str, FileRecord]:
    manifest, _ = read_file(workspace, DATA_ROOT, f"{folder}/{MANIFEST_FILE}", "manifest")
    records = {MANIFEST_FILE: manifest}
    for name in (CONTENT_FILE, TRACE_FILE, COSTS_FILE):
        record, _ = read_file(
            workspace,
            DATA_ROOT,
            f"{folder}/{name}",
            "comparison",
            expected=stored.manifest.files[name],
            manifest=manifest.artifact_id,
        )
        records[name] = record
    return records


def _model_query(workspace: Path, stored: StoredComparison) -> StoredQuery | None:
    """La primera consulta publicada del estimador."""
    for request_id, folder in sorted(stored.trace.queries.items()):
        if request_id.endswith("-model") and folder:
            return read_query(workspace / folder)
    return None


def _model_id(workspace: Path, stored: StoredComparison) -> str | None:
    """El paquete del estimador: el de su primera consulta publicada."""
    query = _model_query(workspace, stored)
    return None if query is None else query.manifest.bundle_id


def _final_links(workspace: Path, stored: StoredComparison, folder: str) -> tuple[str, str]:
    """La partición del modelo de una comparación final y la selección que lo eligió.

    Raises:
        CargaError: si no hay consulta del estimador o no hay exactamente una selección cuyo
            ganador sea del entrenamiento del paquete, en su misma partición.
    """
    query = _model_query(workspace, stored)
    if query is None:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA, "la comparación final no consultó al modelo", folder
        )
    bundle = query.manifest.bundle_folder
    manifest, data = read_file(workspace, DATA_ROOT, f"{bundle}/{BUNDLE_MANIFEST}", "manifest")
    listed = BundleManifest.model_validate_json(data)
    _, contract_data = read_file(
        workspace,
        DATA_ROOT,
        f"{bundle}/{MODEL_MANIFEST_FILE}",
        "model_manifest",
        expected=listed.files[MODEL_MANIFEST_FILE],
        manifest=manifest.artifact_id,
    )
    contract = ModelManifest.model_validate_json(contract_data)
    found: list[str] = []
    root = workspace / SELECTIONS / stored.content.case_id
    for candidate in sorted(root.iterdir()) if root.is_dir() else []:
        selection = read_selection(candidate).selection
        winner = next(
            (c for c in selection.candidates if c.model_id == selection.winner_model_id), None
        )
        if (
            winner is not None
            and winner.training_id == contract.training_run_id
            and selection.split_id == contract.split_id
        ):
            found.append(selection.selection_id)
    if len(found) != 1:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA,
            f"la comparación final necesita una sola selección del entrenamiento "
            f"{contract.training_run_id}; hay {len(found)}",
            folder,
        )
    return contract.split_id, found[0]


def _cost_rows(
    experiment: str, stored: StoredComparison, entorno_id: str, source: FileRecord, unit: Unit
) -> None:
    costs = stored.costs
    measured = stored.manifest.created_at
    common: Row = {"experimento_id": experiment, "entorno_id": entorno_id, "medido_en": measured}
    for cost in costs.initial:
        kind = COST_TYPES.get(cost.alternative)
        if kind is None or cost.wall_s is None:
            continue  # plan vigente y Webster no tienen costo inicial; sin tiempo, no hay fila
        unit.add(
            "evaluacion.costos",
            {
                **common,
                "costo_id": f"{experiment}|initial|{cost.alternative}",
                "proceso_tipo": kind,
                "proceso_id": f"{experiment}|{cost.alternative}",
                "etapa": "initial",
                "duracion_s": cost.wall_s,
                "simulaciones": cost.simulations,
                "consultas": None,
                "alternativa": cost.alternative,
                "estimado": cost.estimated,
                "nota": cost.note,
            },
            source,
        )
    for kind, values in (
        ("query_cold", costs.query_cold_s),
        ("query_warm", costs.query_warm_median_s),
    ):
        for alternative, seconds in sorted(values.items()):
            if seconds is None:
                continue
            unit.add(
                "evaluacion.costos",
                {
                    **common,
                    "costo_id": f"{experiment}|{kind}|{alternative}",
                    "proceso_tipo": kind,
                    "proceso_id": f"{experiment}|{alternative}",
                    "etapa": "query",
                    "duracion_s": seconds,
                    "simulaciones": None,
                    "consultas": 1,
                    "alternativa": alternative,
                    "estimado": False,
                    "nota": "en frío: abrir el paquete y responder"
                    if kind == "query_cold"
                    else "en caliente: mediana con el paquete abierto",
                },
                source,
            )
    for cost in costs.evaluation:
        if cost.wall_s is None or cost.simulations == 0:
            continue
        unit.add(
            "evaluacion.costos",
            {
                **common,
                "costo_id": f"{experiment}|evaluation|{cost.alternative}",
                "proceso_tipo": "evaluation",
                "proceso_id": f"{experiment}|{cost.alternative}",
                "etapa": "evaluation",
                "duracion_s": cost.wall_s,
                "simulaciones": cost.simulations,
                "consultas": None,
                "alternativa": cost.alternative,
                "estimado": cost.estimated,
                "nota": cost.note,
            },
            source,
        )


def comparison_unit(  # noqa: PLR0912, PLR0915  (la comparación reúne todas sus tablas)
    workspace: Path, folder: str, cases: Mapping[tuple[str, str], Case]
) -> Unit:
    """La unidad de una comparación publicada en ``datos/<folder>`` (ver el módulo).

    Raises:
        TrazabilidadError o EvaluacionError: si la carpeta no está completa o cambió.
        CargaError: INPUT_SCHEMA si falta el caso o una fila no coincide con la comparación.
    """
    stored = read_comparison(workspace / folder)
    content, manifest = stored.content, stored.manifest
    case = cases.get((content.case_id, content.case_version))
    if case is None:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA,
            f"falta el caso {content.case_id} {content.case_version}",
            folder,
        )
    experiment = experiment_id_of(stored)
    unit = Unit(key=f"comparacion:{folder}", kind="comparison")
    records = _files(workspace, stored, folder)
    for record in records.values():
        unit.add_file(record)
    source = records[CONTENT_FILE]
    environment = entorno_row(manifest.environment)
    unit.add("control.entornos", environment, records[MANIFEST_FILE])
    unit.need(
        "experimento.protocolos",
        {"protocolo_id": content.protocol_id},
        f"falta el protocolo {content.protocol_id}",
    )
    model_id = _model_id(workspace, stored)
    if model_id is not None:
        unit.need("aprendizaje.modelos", {"modelo_id": model_id}, f"falta el modelo {model_id}")
    split_id = selection_id = None
    if manifest.kind == "final":
        split_id, selection_id = _final_links(workspace, stored, folder)
        unit.need(
            "aprendizaje.seleccion",
            {"seleccion_id": selection_id},
            f"falta la selección {selection_id}",
        )
    version = manifest.environment.get("commit", "no registrado")
    unit.add(
        "evaluacion.experimentos",
        {
            "experimento_id": experiment,
            "codigo": manifest.experiment_id,
            "tipo": manifest.kind,
            "descripcion": content.description,
            "carpeta": folder,
            "caso_id": content.case_id,
            "caso_version": content.case_version,
            "protocolo_id": content.protocol_id,
            "particion_id": split_id,
            "modelo_id": model_id,
            "seleccion_id": selection_id,
            "alternativas": sorted({plan.alternative for plan in content.plans}),
            "semillas": list(content.seeds),
            "regla_seleccion": content.selection_rule,
            "origen_evidencia": content.evidence_origin,
            "notas": list(content.notes),
            "creado_en": manifest.created_at,
            "huella_experimento": content.experiment_sha256,
            "huella_resultado": manifest.content_id,
            "version_sumo": manifest.sumo_version,
            "entorno_id": environment["entorno_id"],
        },
        source,
    )
    known = identidad.current(workspace)
    entries = {item.scenario_id: known.in_file(item.scenario_file) for item in content.scenarios}
    keys: dict[str, tuple[str, str | None]] = {}
    for row in content.rows:
        if row.scenario_id not in keys:
            entry = entries.get(row.scenario_id) or known.lookup(row.scenario_id)
            keys[row.scenario_id] = (
                (row.scenario_id, row.family_id) if entry is None else (entry.key, entry.family)
            )
    for name in sorted(keys):
        unit.need(
            "experimento.escenarios",
            {"escenario_id": keys[name][0]},
            f"falta el escenario {name}",
        )
    runs = {(r.scenario_id, r.plan_key, r.seed): r.run_id for r in stored.trace.runs if r.run_id}
    plans = {(p.scenario_id, p.alternative): p for p in content.plans}
    plan_ids: dict[tuple[str, str], str] = {}
    comparison_ids: dict[tuple[str, str, int], str] = {}
    for row in content.rows:
        plan = plans[(row.scenario_id, row.alternative)]
        key = (row.scenario_id, row.alternative)
        if plan.plan_s is not None and key not in plan_ids:
            plan_ids[key] = add_plan(unit, case, plan.plan_s, source)
        run_id = (
            None if row.plan_key is None else runs.get((row.scenario_id, row.plan_key, row.seed))
        )
        if run_id is not None:
            unit.need("simulacion.corridas", {"run_id": run_id}, f"falta la corrida {run_id}")
        request_id = etiqueta_id = origin = None
        if row.applicable and row.alternative in QUERY_ALTERNATIVES:
            request_id = row.source_id
            unit.need(
                "aprendizaje.consultas",
                {"request_id": request_id},
                f"falta la consulta {request_id}",
            )
        elif row.applicable and row.alternative == "search":
            etiqueta_id = row.source_id
            unit.need(
                "simulacion.etiquetas",
                {"etiqueta_id": etiqueta_id},
                f"falta la etiqueta {etiqueta_id}",
            )
        else:
            origin = row.source_id
        identifier = f"{experiment}|{row.scenario_id}|{row.alternative}|{row.seed}"
        comparison_ids[(row.scenario_id, row.alternative, row.seed)] = identifier
        unit.add(
            "evaluacion.comparaciones",
            {
                "comparacion_id": identifier,
                "experimento_id": experiment,
                "escenario_id": keys[row.scenario_id][0],
                "familia_id": keys[row.scenario_id][1],
                "alternativa": row.alternative,
                "semilla": row.seed,
                "estado_corrida": row.run_status,
                "aplicable": row.applicable,
                "motivo_no_aplicable": row.reason,
                "run_id": run_id,
                "plan_id": plan_ids.get(key) if row.applicable else None,
                "request_id": request_id,
                "etiqueta_id": etiqueta_id,
                "comparador_id": None,
                "origen_plan": origin,
                "rutas_sha256": row.routes_sha256,
                "red_sha256": row.network_sha256,
            },
            source,
        )
    for item in content.differences:
        first = comparison_ids.get((item.scenario_id, item.alternative_a, item.seed))
        second = comparison_ids.get((item.scenario_id, item.alternative_b, item.seed))
        if first is None or second is None:
            raise CargaError(
                ErrorCode.INPUT_SCHEMA, "una diferencia no tiene sus dos comparaciones", folder
            )
        unit.add(
            "evaluacion.diferencias",
            {
                "diferencia_id": (
                    f"{experiment}|{item.alternative_a}|{item.alternative_b}|{item.metric}|"
                    f"{item.scope}|{item.scenario_id}|{item.seed}"
                ),
                "experimento_id": experiment,
                "comparacion_a_id": first,
                "comparacion_b_id": second,
                "metrica": item.metric,
                "alcance": item.scope,
                "valor_a": item.value_a,
                "valor_b": item.value_b,
                "diferencia": item.difference,
                "unidad": item.unit,
                "censurada": item.censored,
                "veredicto": item.verdict,
                "tolerancia": item.tolerance,
            },
            source,
        )
    for summary in content.summaries:
        unit.add("evaluacion.indicadores", _summary_row(experiment, summary, version), source)
    for alternative, stages in sorted(content.plan_error.items()):
        for stage, summary in sorted(stages.items()):
            for row in _error_rows(experiment, alternative, stage, summary, version):
                unit.add("evaluacion.indicadores", row, source)
    _cost_rows(experiment, stored, str(environment["entorno_id"]), records[COSTS_FILE], unit)
    if TOTAL not in {s.scope for s in content.summaries}:
        unit.notes.append("la comparación no tiene resúmenes del total")
    return unit

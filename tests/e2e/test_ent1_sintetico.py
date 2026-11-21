"""El procedimiento completo de ENT1 con datos sintéticos y SUMO real (DEV21 F4; D6 y D7 de F0).

En una carpeta limpia y con el caso de demostración (dos movimientos, ``tests/fixtures/sumo/demo``)
hace todo seguido, como lo haría el analista:

1. caso, rutas y tipos de vehículo; plan vigente publicado;
2. escenarios (5 familias, 10 escenarios) y partición por familias;
3. búsqueda de referencia en SUMO de cada escenario de entrenamiento y validación, y su etiqueta;
4. conjunto de aprendizaje, entrenamiento de la mediana y paquete;
5. modelo activo, y una consulta que lo usa;
6. comparadores (plan vigente y Webster) y comparación de desarrollo en SUMO con semillas propias;
7. las vistas: construcción, consulta y resultados;
8. exportar la comparación, verificarla y restaurarla en otra carpeta limpia: misma huella;
9. reproducir una corrida desde lo restaurado: equivalente a la original;
10. recuperación (QA31): una corrida cancelada no queda como terminada; cambiar de modelo y volver
    atrás; una vuelta atrás a un modelo incompatible se rechaza.

Tamaño mínimo: B = 3, 2 semillas de búsqueda, 2 finalistas con 2 semillas, 2 semillas de
comparación. Unos minutos con SUMO.
"""

import hashlib
import json
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from baselines_tools import parameters
from prepared_inputs import DEMO_NET, DURATIONS, FIXTURES, ROUTES, TYPES, json_of
from search_tools import protocol as demo_protocol
from semaforo.app.evaluate_commands import read_comparison, run_experiment
from semaforo.app.evaluate_report import report_comparison
from semaforo.app.export_commands import export_object, verify_export
from semaforo.app.model_commands import (
    activate_model,
    package_model,
    rollback_model,
    show_active,
    train_model,
)
from semaforo.app.plan_commands import estimate_plan
from semaforo.app.replica import replicate
from semaforo.app.report_commands import report_build, report_query
from semaforo.app.scenario_commands import generate_scenario_set
from semaforo.app.simulate import run_prepared
from semaforo.app.split_commands import create_split_set
from semaforo.aprendizaje.dataset import build_dataset
from semaforo.aprendizaje.dataset_format import publish_dataset
from semaforo.aprendizaje.split_store import read_split
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.network_map import build_network_map
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.feasibility import prepare
from semaforo.referencias.comparators import compute_comparators, publish_comparators
from semaforo.referencias.evaluation import SearchSetup, run_search
from semaforo.referencias.label import publish_label
from semaforo.referencias.search import generate_candidates
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY
from semaforo.simulacion.compiler import compile_program, publish_program
from semaforo.simulacion.demand_inputs import RouteTable, VehicleTypes
from semaforo.simulacion.prepare import canonical_json_sha256
from semaforo.trazabilidad.store import read_run

pytestmark = pytest.mark.sumo

CASE_ID = "SYNTHETIC_DEMO"
NOW = datetime(2026, 11, 21, 12, 0, 0, tzinfo=UTC)
FAMILIES = [  # (familia, N_S mín, N_S máx, E_W mín, E_W máx)
    ("FAM_A", 380, 420, 180, 220),
    ("FAM_B", 430, 470, 200, 240),
    ("FAM_C", 480, 520, 220, 260),
    ("FAM_D", 300, 340, 150, 190),
    ("FAM_E", 520, 560, 240, 280),
]
COMPARISON_SEEDS = [4001, 4002]


def write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def setup_case(workspace: Path) -> Path:
    """Caso, red, orden de ajuste, rutas y tipos, como en ``datos/``."""
    case_dir = workspace / "casos" / CASE_ID
    case_dir.mkdir(parents=True)
    shutil.copy(DEMO_NET, case_dir / "demo.net.xml")
    data = json_of("case.json")
    data["network"] = {
        "artifact_id": "red",
        "path": "demo.net.xml",
        "sha256": hashlib.sha256((case_dir / "demo.net.xml").read_bytes()).hexdigest(),
    }
    case_path = write_json(case_dir / "case.json", data)
    case = read_case(case_path)
    variable = [slot.id for slot in case.slots if slot.kind == "variable"]
    order = AdjustOrder(
        case_id=case.case_id,
        case_version=case.case_version,
        cut_order=variable[::-1],
        evidence=["recorrido ENT1"],
    )
    (case_dir / "orden_de_ajuste.json").write_text(order.model_dump_json(), encoding="utf-8")
    write_json(workspace / "escenarios" / CASE_ID / "rutas.json", ROUTES)
    write_json(workspace / "escenarios" / CASE_ID / "tipos.json", TYPES)
    return case_path


def spec_file(tmp_path: Path) -> Path:
    data: dict[str, Any] = json.loads((FIXTURES / "scenario_spec.json").read_text("utf-8"))
    data["spec_id"] = "SPEC_ENT1"
    data["families"] = [
        {
            "family_id": family,
            "variants": 2,
            "seeds": 1,
            "demand": [
                {
                    "movement_id": "N_S",
                    "flow_vph": {"min": ns_min, "max": ns_max},
                    "composition": {"car": 0.9, "bus": 0.1},
                },
                {
                    "movement_id": "E_W",
                    "flow_vph": {"min": ew_min, "max": ew_max},
                    "composition": {"car": 1.0, "bus": 0.0},
                },
            ],
        }
        for family, ns_min, ns_max, ew_min, ew_max in FAMILIES
    ]
    return write_json(tmp_path / "especificacion.json", data)


@pytest.fixture(scope="module")
def ent1(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Todo el procedimiento, una vez: cada prueba revisa una parte de lo que dejó."""
    root = tmp_path_factory.mktemp("ent1")
    workspace = root / "datos"
    case_path = setup_case(workspace)
    case = read_case(case_path)
    order = read_case_order(case_path)
    prepared = prepare(case, order)
    network = build_network_map(case_path.parent / "demo.net.xml", case)

    # Plan vigente y protocolo.
    program = publish_program(
        workspace / "derivados/programas", case, compile_program(case, network, DURATIONS), NOW
    )
    rules = demo_protocol(search_budget=3, protocol_id="PROTOCOL_ENT1")
    protocol_path = write_json(
        workspace / "derivados/protocolos" / CASE_ID / "ent1.json", rules.model_dump(mode="json")
    )

    # Escenarios y partición.
    generated = generate_scenario_set(workspace, case_path, spec_file(root), seed=7, now=NOW)
    set_folder = workspace / generated.folder
    split = create_split_set(workspace, set_folder, seed=11, now=NOW)
    stored_split = read_split(workspace / str(split.folder))
    scenario_set = read_scenario_set(set_folder)
    roles = {a.scenario_id: (a.partition, a.group_id) for a in stored_split.split.assignments}

    # Búsqueda de referencia y etiquetas (entrenamiento y validación; la prueba no se toca).
    routes = RouteTable.model_validate(ROUTES)
    types = VehicleTypes.model_validate(TYPES)
    labels: dict[str, Path] = {}
    for scenario in scenario_set.scenarios:
        if roles[scenario.scenario_id][0] == "test":
            continue
        setup = SearchSetup(
            case=case,
            case_dir=case_path.parent,
            network_map=network,
            scenario=scenario,
            routes=routes,
            vehicle_types=types,
            protocol=rules,
            programs_root=workspace / "derivados/programas",
            inputs_root=workspace / "derivados/entradas",
            runs_root=workspace / "ejecuciones",
            sumo_options={},
            policy=DEV16_DEVELOPMENT_POLICY,
        )
        candidates = generate_candidates(
            prepared,
            scenario_id=scenario.scenario_id,
            budget=rules.search_budget,
            attempt_limit=rules.sampling_attempt_limit,
            seed=rules.seeds.search[0],
            current_plan=DURATIONS,
            menu_id="ENT1",
        )
        journal = workspace / "evidencia/busquedas" / scenario.scenario_id / "bitacora.jsonl"
        journal.parent.mkdir(parents=True, exist_ok=True)
        outcome = run_search(setup, candidates, journal, workers=4)
        labels[scenario.scenario_id] = publish_label(workspace, setup, outcome, NOW)

    # Conjunto, entrenamiento, paquete y modelo activo.
    dataset = publish_dataset(
        workspace,
        build_dataset(
            case,
            scenario_set,
            stored_split,
            workspace / "derivados/referencias" / CASE_ID,
            rules.protocol_id,
        ),
        clock=lambda: NOW,
    )
    trained = train_model(workspace, dataset.folder, "median", environment={"commit": "e2e"})
    bundle = package_model(workspace, dataset.folder, workspace / trained.folder, case_path)
    pointer = activate_model(workspace, workspace / bundle.folder, case_path)

    # Una consulta con el modelo activo, para un escenario de validación.
    validation = sorted(s for s, (p, _) in roles.items() if p == "validation")
    first = next(s for s in scenario_set.scenarios if s.scenario_id == validation[0])
    request = json_of("request.json")
    request.update(
        request_id="ENT1-CONSULTA-1",
        case_id=case.case_id,
        case_version=case.case_version,
        demand=[row.model_dump(mode="json") for row in first.request.demand],
    )
    query = estimate_plan(workspace, write_json(root / "solicitud.json", request), case_path)

    # Comparadores (para los parámetros de Webster) y comparación de desarrollo.
    comparators = publish_comparators(
        workspace, compute_comparators(prepared, first, parameters(), program), NOW
    )
    scenario_files = {
        s.scenario_id: f"{generated.folder}/escenarios/{s.scenario_id}.json"
        for s in scenario_set.scenarios
    }

    def rel(path: Path) -> str:
        return path.resolve().relative_to(workspace.resolve()).as_posix()

    experiment: dict[str, Any] = {
        "schema_version": "1.0.0",
        "experiment_id": "ENT1-SINTETICO",
        "kind": "development",
        "description": "Recorrido completo de ENT1 con datos sintéticos (DEV21 F4).",
        "case_file": rel(case_path),
        "protocol_id": rules.protocol_id,
        "protocol_sha256": canonical_json_sha256(
            json.loads(protocol_path.read_text(encoding="utf-8"))
        ),
        "split_folder": str(split.folder),
        "dataset_folder": rel(dataset.folder),
        "routes_file": f"escenarios/{CASE_ID}/rutas.json",
        "vehicle_types_file": f"escenarios/{CASE_ID}/tipos.json",
        "current_program": rel(program),
        "webster_parameters_from": rel(comparators),
        "bundles": {"model": bundle.folder},
        "trainings": {"model": trained.folder},
        "selection_rule": DEV16_DEVELOPMENT_POLICY.rule_id,
        "sumo_options": {},
        "scenarios": [
            {
                "scenario_id": sid,
                "family_id": roles[sid][1],
                "role": "validation",
                "scenario_file": scenario_files[sid],
                "label_folder": rel(labels[sid]),
            }
            for sid in validation
        ],
        "seeds": COMPARISON_SEEDS,
        "tolerances": {"delay": 2.0, "queue": 0.0, "stops": 0.0},
        "bootstrap": {"level": 0.95, "replicates": 200, "seed": 20},
        "pairs": [["model", "current_plan"], ["model", "search"], ["model", "webster"]],
    }
    experiment_path = write_json(root / "experimento.json", experiment)
    compared = run_experiment(
        workspace, experiment_path, protocol_path, workers=4, require_clean_code=False
    )

    # Vistas.
    build_view = report_build(workspace, case_path, NOW)
    query_view = report_query(workspace, query.folder, NOW)  # type: ignore[arg-type]
    results_view = report_comparison(workspace, compared.folder, NOW)

    # Exportar, verificar y restaurar en otra carpeta limpia.
    package = root / "exportado"
    exported = export_object(
        workspace, "comparison", str(compared.folder), package, environment={"commit": "e2e"}
    )
    restored = root / "restaurado"
    shutil.copytree(package, restored)
    return {
        "root": root,
        "workspace": workspace,
        "case_path": case_path,
        "roles": roles,
        "labels": labels,
        "bundle": bundle,
        "pointer": pointer,
        "query": query,
        "compared": compared,
        "views": (build_view, query_view, results_view),
        "exported": exported,
        "restored": restored,
        "dataset": dataset,
    }


def test_the_partition_keeps_the_test_family_unsearched(ent1: dict[str, Any]) -> None:
    roles = ent1["roles"]
    tests = {s for s, (p, _) in roles.items() if p == "test"}
    assert tests, "la partición debe reservar una familia de prueba"
    assert tests.isdisjoint(ent1["labels"])  # la prueba no se busca ni se etiqueta


def test_the_model_was_trained_packaged_and_activated(ent1: dict[str, Any]) -> None:
    assert ent1["dataset"].manifest.counts["train"] > 0
    assert ent1["pointer"].bundle_id == ent1["bundle"].bundle_id
    assert ent1["query"].model_source == "activo"
    assert ent1["query"].response.status in {"accepted", "corrected"}


def test_the_comparison_ran_every_plan_with_the_same_demand(ent1: dict[str, Any]) -> None:
    stored = read_comparison(ent1["compared"].folder)
    content = stored.content
    assert content.kind == "development"
    assert content.seeds == COMPARISON_SEEDS
    applicable = [r for r in content.rows if r.applicable]
    assert applicable and all(r.run_status == "succeeded" for r in applicable)
    assert {p.alternative for p in content.plans} >= {"model", "current_plan", "search", "webster"}


def test_the_three_views_were_published(ent1: dict[str, Any]) -> None:
    workspace = ent1["workspace"]
    build_view, query_view, results_view = ent1["views"]
    build_html = (workspace / build_view.index).read_text(encoding="utf-8")
    assert "Construcción del modelo" in build_html
    # Cada fase tiene lo suyo, salvo la selección entre candidatos (``model select``): ENT1 es
    # «generar, ejecutar escenarios, reservar particiones, buscar referencias, entrenar y
    # consultar» (documento 03); la vista lo dice en vez de esconderlo.
    assert build_html.count("Todavía no hay nada publicado") == 2  # en el resumen y en su sección
    assert 'Selección del modelo</th><td><span class="estado none">' in build_html
    assert query_view.state in {"Aceptada tal cual", "Corregida"}
    results = (results_view.folder / "informe.html").read_text(encoding="utf-8")
    assert "Cobertura de las consultas (I10)" in results
    assert "Limitaciones" in results


def test_the_export_restores_in_a_clean_folder_with_the_same_hash(ent1: dict[str, Any]) -> None:
    restored = ent1["restored"]
    manifest = verify_export(restored)
    assert manifest == ent1["exported"]
    assert not any("outputs/" in name for name in manifest.files)
    original = read_comparison(ent1["compared"].folder)
    folder = restored / ent1["compared"].folder.resolve().relative_to(ent1["workspace"].resolve())
    again = read_comparison(folder)  # recalcula filas, diferencias y resúmenes desde lo restaurado
    assert again.manifest.content_id == original.manifest.content_id


def test_a_restored_run_reproduces_the_original(ent1: dict[str, Any]) -> None:
    workspace, restored = ent1["workspace"], ent1["restored"]
    stored = read_comparison(ent1["compared"].folder)
    run_id = next(r.run_id for r in stored.trace.runs if r.run_id is not None)
    inputs = restored / "ejecuciones" / run_id / "inputs"
    repeated = run_prepared(inputs, workspace)
    assert repeated.status == "succeeded"
    report, _ = replicate(workspace, run_id, repeated.run_id)
    assert report.verdict == "equivalent"


def test_a_cancelled_run_is_never_left_as_succeeded(ent1: dict[str, Any]) -> None:
    workspace = ent1["workspace"]
    stored = read_comparison(ent1["compared"].folder)
    run_id = next(r.run_id for r in stored.trace.runs if r.run_id is not None)
    cancel = threading.Event()
    cancel.set()
    report = run_prepared(workspace / "ejecuciones" / run_id / "inputs", workspace, cancel=cancel)
    assert report.status == "cancelled"
    assert read_run(workspace / "ejecuciones", report.run_id).status == "cancelled"


def test_switching_models_and_rolling_back(ent1: dict[str, Any]) -> None:
    workspace, case_path = ent1["workspace"], ent1["case_path"]
    dataset = ent1["dataset"].folder
    retrained = train_model(workspace, dataset, "median", environment={"commit": "e2e-2"})
    second = package_model(workspace, dataset, workspace / retrained.folder, case_path)
    switched = activate_model(workspace, workspace / second.folder, case_path)
    assert switched.previous_bundle_folder == ent1["pointer"].bundle_folder
    back = rollback_model(workspace, case_path)
    assert back.bundle_folder == ent1["pointer"].bundle_folder
    pointer, problem = show_active(workspace, case_path)
    assert pointer is not None and problem is None


def test_a_rollback_after_the_case_changes_is_refused(ent1: dict[str, Any]) -> None:
    workspace, case_path = ent1["workspace"], ent1["case_path"]
    order_path = case_path.parent / "orden_de_ajuste.json"
    original = order_path.read_text(encoding="utf-8")
    data = json.loads(original)
    data["cut_order"] = data["cut_order"][::-1]
    order_path.write_text(json.dumps(data), encoding="utf-8")
    try:
        with pytest.raises(DomainError) as caught:
            rollback_model(workspace, case_path)
        assert caught.value.code == ErrorCode.MODEL_INCOMPATIBLE
    finally:
        order_path.write_text(original, encoding="utf-8")

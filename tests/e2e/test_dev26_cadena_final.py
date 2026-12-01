"""La cadena de la prueba final, de punta a punta, con datos sintéticos, SUMO y una base temporal.

Ensayo pedido por el PO (DEV26, 2026-11-30, «congelar con hito»): antes de abrir la prueba real se
recorre toda la cadena en un caso de juguete (dos movimientos, ``tests/fixtures/sumo/demo``):

1. caso, escenarios (5 familias), partición, búsqueda y etiqueta de **cada** escenario;
2. conjunto, mediana y XGBoost, selección del modelo en SUMO y paquetes;
3. carga en una base temporal y los tres hitos: el protocolo **en borrador** se congela por hito
   con la huella de su archivo, la partición y el paquete del modelo ganador;
4. ``evaluate run`` final en los escenarios de prueba con las semillas finales del protocolo, y la
   mediana (o XGBoost) como referencia aparte;
5. métricas, carga de la comparación (sus corridas en la etapa ``final``) y apertura de la prueba:
   el usuario de lectura no ve los indicadores antes y sí después.
"""

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from baselines_tools import parameters
from bd_tools import rows_of, scalar
from prepared_inputs import DEMO_NET, DURATIONS, FIXTURES, ROUTES, TYPES, json_of
from search_tools import protocol as demo_protocol
from semaforo.app.bd_commands import register_milestone
from semaforo.app.evaluate_commands import read_comparison, run_experiment
from semaforo.app.model_commands import package_model, select_model, train_model
from semaforo.app.scenario_commands import generate_scenario_set
from semaforo.app.split_commands import create_split_set
from semaforo.aprendizaje.dataset import build_dataset
from semaforo.aprendizaje.dataset_format import publish_dataset
from semaforo.aprendizaje.split_store import read_split
from semaforo.bd.carga.evaluacion import experiment_id_of
from semaforo.bd.carga.hitos import MilestoneKind
from semaforo.bd.carga.motor import LoadOptions, LoadReport, load_workspace
from semaforo.bd.conexion import BdError
from semaforo.bd.metricas import publish_missing
from semaforo.caso.adjust_order_file import read_case_order
from semaforo.caso.case_validation import read_case
from semaforo.caso.network_map import build_network_map
from semaforo.datos.scenario_set import read_scenario_set
from semaforo.dominio.adjust_order import AdjustOrder
from semaforo.dominio.feasibility import prepare
from semaforo.referencias.comparators import compute_comparators, publish_comparators
from semaforo.referencias.evaluation import SearchSetup, run_search
from semaforo.referencias.label import publish_label
from semaforo.referencias.search import generate_candidates
from semaforo.referencias.selection import DEV16_DEVELOPMENT_POLICY
from semaforo.simulacion.compiler import compile_program, publish_program
from semaforo.simulacion.demand_inputs import RouteTable, VehicleTypes
from semaforo.simulacion.prepare import canonical_json_sha256

pytestmark = [pytest.mark.sumo, pytest.mark.bd]

CASE_ID = "SYNTHETIC_DEMO"
PROTOCOL_ID = "PROTOCOL_DEV26"
NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)
FAMILIES = [  # (familia, N_S mín, N_S máx, E_W mín, E_W máx): 9, para que XGBoost tenga 4 bloques
    (f"FAM_{index}", 300 + 30 * index, 340 + 30 * index, 150 + 15 * index, 190 + 15 * index)
    for index in range(9)
]
GRID = [{"config_id": "d2-n010-vector", "max_depth": 2, "n_estimators": 10, "inputs": "vector"}]
OPEN = ("rejected", "pending", "not_loadable")


def write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def setup_case(workspace: Path) -> Path:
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
        evidence=["ensayo DEV26"],
    )
    (case_dir / "orden_de_ajuste.json").write_text(order.model_dump_json(), encoding="utf-8")
    write_json(workspace / "escenarios" / CASE_ID / "rutas.json", ROUTES)
    write_json(workspace / "escenarios" / CASE_ID / "tipos.json", TYPES)
    return case_path


def spec_file(root: Path) -> Path:
    data: dict[str, Any] = json.loads((FIXTURES / "scenario_spec.json").read_text("utf-8"))
    data["spec_id"] = "SPEC_DEV26"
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
    return write_json(root / "especificacion.json", data)


def repository_with_acta(root: Path) -> tuple[Path, str]:
    repository = root / "repo"
    (repository / "docs" / "actas").mkdir(parents=True)
    acta = "docs/actas/hitos-dev26.md"
    (repository / acta).write_text("Acta de prueba de los hitos.\n", encoding="utf-8")
    git = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@example.com"]
    for arguments in (["init", "-q"], ["add", acta], ["commit", "-q", "-m", "acta"]):
        subprocess.run([*git, "-C", str(repository), *arguments], check=True, capture_output=True)  # noqa: S603
    return repository, acta


def open_units(report: LoadReport) -> list[tuple[str, str, object]]:
    return [(u.key, u.status, u.detail) for u in report.units if u.status in OPEN]


@pytest.fixture(scope="module")
def chain(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Todo lo que se hace antes de la base: casos, búsquedas, modelos, selección y paquetes."""
    root = tmp_path_factory.mktemp("dev26")
    workspace = root / "datos"
    case_path = setup_case(workspace)
    case = read_case(case_path)
    prepared = prepare(case, read_case_order(case_path))
    network = build_network_map(case_path.parent / "demo.net.xml", case)
    program = publish_program(
        workspace / "derivados/programas", case, compile_program(case, network, DURATIONS), NOW
    )
    rules = demo_protocol(search_budget=3, protocol_id=PROTOCOL_ID)
    assert rules.status == "draft"
    protocol_path = write_json(
        workspace / "derivados/protocolos" / CASE_ID / "dev26.json", rules.model_dump(mode="json")
    )

    generated = generate_scenario_set(workspace, case_path, spec_file(root), seed=7, now=NOW)
    set_folder = workspace / generated.folder
    split = create_split_set(workspace, set_folder, seed=11, now=NOW)
    stored_split = read_split(workspace / str(split.folder))
    scenario_set = read_scenario_set(set_folder)
    roles = {a.scenario_id: (a.partition, a.group_id) for a in stored_split.split.assignments}

    # Búsqueda y etiqueta de todos los escenarios, como en M1 (también los de prueba).
    labels: dict[str, Path] = {}
    for scenario in scenario_set.scenarios:
        setup = SearchSetup(
            case=case,
            case_dir=case_path.parent,
            network_map=network,
            scenario=scenario,
            routes=RouteTable.model_validate(ROUTES),
            vehicle_types=VehicleTypes.model_validate(TYPES),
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
            menu_id="DEV26",
        )
        journal = workspace / "evidencia/busquedas" / scenario.scenario_id / "bitacora.jsonl"
        journal.parent.mkdir(parents=True, exist_ok=True)
        outcome = run_search(setup, candidates, journal, workers=4)
        labels[scenario.scenario_id] = publish_label(workspace, setup, outcome, NOW)

    dataset = publish_dataset(
        workspace,
        build_dataset(
            case,
            scenario_set,
            stored_split,
            workspace / "derivados/referencias" / CASE_ID,
            PROTOCOL_ID,
        ),
        clock=lambda: NOW,
    )
    median = train_model(workspace, dataset.folder, "median", environment={"commit": "e2e"})
    grid = write_json(root / "grid.json", GRID)
    boosted = train_model(workspace, dataset.folder, "xgboost", grid, environment={"commit": "e2e"})

    def rel(path: Path) -> str:
        return path.resolve().relative_to(workspace.resolve()).as_posix()

    config = write_json(
        root / "seleccion.json",
        {
            "case_dir": f"casos/{CASE_ID}",
            "protocol": rel(protocol_path),
            "scenarios": f"{generated.folder}/escenarios",
            "routes": f"escenarios/{CASE_ID}/rutas.json",
            "vehicle_types": f"escenarios/{CASE_ID}/tipos.json",
            "current_program": rel(program),
            "sumo_options": {},
            "selection_rule": DEV16_DEVELOPMENT_POLICY.rule_id,
            "candidates": {"median": str(median.folder), "xgboost": str(boosted.folder)},
            "journal": "evidencia/selecciones/dev26.jsonl",
        },
    )
    selected = select_model(workspace, workspace / str(dataset.folder), config, workers=4)
    assert selected.status == "published", selected
    assert selected.winner in {"median", "xgboost"}, selected
    other = "xgboost" if selected.winner == "median" else "median"
    trainings = {"median": median, "xgboost": boosted}
    bundles = {
        name: package_model(
            workspace, dataset.folder, workspace / trainings[name].folder, case_path
        )
        for name in ("median", "xgboost")
    }
    comparators = publish_comparators(
        workspace,
        compute_comparators(
            prepared,
            next(s for s in scenario_set.scenarios if roles[s.scenario_id][0] == "validation"),
            parameters(),
            program,
        ),
        NOW,
    )
    test = sorted(s for s, (p, _) in roles.items() if p == "test")
    experiment = {
        "schema_version": "1.0.0",
        "experiment_id": "DEV26-ENSAYO",
        "kind": "final",
        "description": "Ensayo de la cadena de la prueba final (DEV26) con datos sintéticos.",
        "case_file": rel(case_path),
        "protocol_id": PROTOCOL_ID,
        "protocol_sha256": canonical_json_sha256(
            json.loads(protocol_path.read_text(encoding="utf-8"))
        ),
        "split_folder": rel(workspace / str(split.folder)),
        "dataset_folder": rel(workspace / str(dataset.folder)),
        "routes_file": f"escenarios/{CASE_ID}/rutas.json",
        "vehicle_types_file": f"escenarios/{CASE_ID}/tipos.json",
        "current_program": rel(program),
        "webster_parameters_from": rel(comparators),
        "bundles": {
            "model": rel(workspace / str(bundles[selected.winner].folder)),
            other: rel(workspace / str(bundles[other].folder)),
        },
        "trainings": {
            "model": rel(workspace / str(trainings[selected.winner].folder)),
            other: rel(workspace / str(trainings[other].folder)),
        },
        "selection_rule": DEV16_DEVELOPMENT_POLICY.rule_id,
        "sumo_options": {},
        "scenarios": [
            {
                "scenario_id": sid,
                "family_id": roles[sid][1],
                "role": "validation",
                "scenario_file": f"{generated.folder}/escenarios/{sid}.json",
                "label_folder": rel(labels[sid]),
            }
            for sid in test
        ],
        "seeds": list(rules.seeds.final),
        "tolerances": {"delay": 2.0, "queue": 0.0, "stops": 0.0},
        "bootstrap": {"level": 0.95, "replicates": 200, "seed": 20},
        "pairs": [
            ["model", "current_plan"],
            ["model", other],
            ["model", "search"],
            ["model", "webster"],
        ],
    }
    return {
        "root": root,
        "workspace": workspace,
        "protocol_path": protocol_path,
        "experiment_path": write_json(root / "experimento.json", experiment),
        "split_id": stored_split.split.split_id,
        "model_bundle": bundles[selected.winner],
        "test": test,
        "final_seeds": list(rules.seeds.final),
    }


def test_the_final_test_runs_after_its_freezes_and_opens_in_order(
    chain: dict[str, Any], base: str
) -> None:
    workspace: Path = chain["workspace"]
    repository, acta = repository_with_acta(chain["root"])
    options = LoadOptions(repository=repository)

    # 1. Sin hitos, la prueba final no corre.
    with pytest.raises(Exception, match="congelado por hito"):
        run_experiment(
            workspace, chain["experiment_path"], chain["protocol_path"], require_clean_code=False
        )

    # 2. Todo lo publicado entra en la base.
    publish_missing(workspace)
    first = load_workspace(workspace, options, database=base)
    assert open_units(first) == []

    # 3. Los tres hitos, con el protocolo en borrador.
    bundle_id = chain["model_bundle"].bundle_id
    milestones: list[tuple[MilestoneKind, str]] = [
        ("protocol_frozen", PROTOCOL_ID),
        ("split_frozen", chain["split_id"]),
        ("model_frozen", bundle_id),
    ]
    for kind, target in milestones:
        register_milestone(
            workspace,
            repository,
            kind=kind,
            target=target,
            acta=acta,
            responsible="prueba",
            database=base,
        )
    assert json.loads(chain["protocol_path"].read_text(encoding="utf-8"))["status"] == "draft"

    # 4. La prueba final: escenarios de prueba y semillas finales.
    result = run_experiment(
        workspace,
        chain["experiment_path"],
        chain["protocol_path"],
        workers=4,
        require_clean_code=False,
    )
    stored = read_comparison(workspace / result.folder)
    assert stored.content.kind == "final"
    assert sorted(stored.content.seeds) == sorted(chain["final_seeds"])
    assert {p.scenario_id for p in stored.content.plans} == set(chain["test"])

    # 5. Su carga: corridas en la etapa final y experimento con partición y selección.
    publish_missing(workspace)
    second = load_workspace(workspace, options, database=base)
    assert open_units(second) == []
    experiment = experiment_id_of(stored)
    linked = rows_of(
        base,
        "SELECT tipo, particion_id, modelo_id, seleccion_id IS NOT NULL "
        "FROM evaluacion.experimentos",
        role="semaforo_carga",
    )
    assert linked == [("final", chain["split_id"], bundle_id, True)]
    finals = scalar(base, "SELECT count(*) FROM simulacion.corridas WHERE etapa = 'final'")
    assert finals == len(stored.trace.runs)

    # 6. Cegado: la lectura no ve los indicadores hasta abrir la prueba.
    seen = "SELECT count(*) FROM vistas.indicadores_finales"
    assert rows_of(base, seen) == [(0,)]
    register_milestone(
        workspace,
        repository,
        kind="test_opened",
        target=experiment,
        acta=acta,
        responsible="prueba",
        partition=chain["split_id"],
        database=base,
    )
    assert rows_of(base, seen)[0][0] > 0

    # 7. Un segundo congelamiento del mismo protocolo se rechaza.
    with pytest.raises(BdError):
        register_milestone(
            workspace,
            repository,
            kind="protocol_frozen",
            target=PROTOCOL_ID,
            acta=acta,
            responsible="prueba",
            database=base,
        )

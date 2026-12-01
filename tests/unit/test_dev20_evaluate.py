"""El comando de comparación (DEV20 F2; QA18, QA25, QA28 y QA30), sin SUMO.

- Archivo del experimento: rutas que no salen del espacio de trabajo, pares válidos, un paquete y
  un entrenamiento por modelo, una tolerancia por métrica.
- QA18 y criterio 7: un escenario de la prueba (o de entrenamiento, o desconocido) detiene una
  comparación de desarrollo con ``SPLIT_LEAKAGE`` **sin leer ninguna etiqueta**; uno de
  demostración no puede estar en la partición; las semillas se comprueban antes de leer el caso.
- Protocolo: debe ser el que nombra el archivo (identificador y huella); una comparación final
  exige el protocolo congelado.
- Bitácora: se reanuda sin repetir corridas; una de otra comparación se rechaza; una línea a medio
  escribir se ignora; una corrida fallida queda como fallida (D7).
- Publicado e informe (QA30): una comparación alterada no se lee; el informe escapa el texto y
  muestra los «no aplicables», los fallos, los denominadores y los costos por separado.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from comparison_tools import (
    NOW,
    SEEDS,
    measured,
    publish_comparison,
)
from search_tools import FINAL_SEEDS, protocol
from semaforo.app import evaluate_commands
from semaforo.app.evaluate_commands import (
    CONTENT_FILE,
    canonical_bytes,
    check_frozen,
    prepare_experiment,
    read_comparison,
)
from semaforo.app.evaluate_report import report_comparison
from semaforo.bd.carga.hitos import Milestone, MilestoneKind, publish_milestone
from semaforo.cli.main import main
from semaforo.dominio.errors import DomainError, ErrorCode
from semaforo.dominio.split import Assignment, Split
from semaforo.evaluacion import compare_runs
from semaforo.evaluacion.compare import (
    TOTAL,
    Measure,
    failed_seed_run,
)
from semaforo.evaluacion.compare_runs import PlannedRun, RunRecord, RunSetup, simulate_plans
from semaforo.evaluacion.errors import EvaluacionError
from semaforo.evaluacion.experiment import ExperimentSpec, check_roles, read_experiment
from semaforo.simulacion.prepare import canonical_json_sha256
from semaforo.trazabilidad.hashing import sha256_file


def spec_data(**changes: object) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "1.0.0",
        "experiment_id": "PRUEBA-01",
        "kind": "development",
        "description": "comparación de prueba",
        "case_file": "casos/demo/case.json",
        "protocol_id": protocol().protocol_id,
        "protocol_sha256": canonical_json_sha256(protocol().model_dump(mode="json")),
        "split_folder": "derivados/particiones/demo/x",
        "dataset_folder": "derivados/conjuntos/demo/x",
        "routes_file": "escenarios/demo/rutas.json",
        "vehicle_types_file": "escenarios/demo/tipos.json",
        "current_program": "derivados/programas/demo/x",
        "webster_parameters_from": "derivados/comparadores/demo/x",
        "bundles": {"model": "derivados/paquetes/demo/m", "xgboost": "derivados/paquetes/demo/x"},
        "trainings": {
            "model": "derivados/entrenamientos/m",
            "xgboost": "derivados/entrenamientos/x",
        },
        "selection_rule": "selection-1.2.0",
        "sumo_options": {"lateral-resolution": 0.8},
        "scenarios": [
            {
                "scenario_id": "V1",
                "family_id": "G1",
                "role": "validation",
                "scenario_file": "escenarios/V1.json",
                "label_folder": "derivados/referencias/demo/V1",
            }
        ],
        "seeds": SEEDS,
        "tolerances": {"delay": 2.0, "queue": 0.0, "stops": 0.0},
        "bootstrap": {"level": 0.95, "replicates": 200, "seed": 20},
        "pairs": [["model", "current_plan"], ["model", "webster"]],
    }
    data.update(changes)
    return data


def spec(**changes: object) -> ExperimentSpec:
    return ExperimentSpec.model_validate(spec_data(**changes), strict=False)


def scenario(sid: str, family: str, role: str = "validation") -> dict[str, Any]:
    return {
        "scenario_id": sid,
        "family_id": family,
        "role": role,
        "scenario_file": f"escenarios/{sid}.json",
        "label_folder": f"derivados/referencias/demo/{sid}",
    }


# --- el archivo del experimento ------------------------------------------------------------------


def test_a_valid_experiment_file_is_read(tmp_path: Path) -> None:
    path = tmp_path / "experimento.json"
    path.write_text(json.dumps(spec_data()), encoding="utf-8")
    read = read_experiment(path)
    assert read.seeds == SEEDS
    assert read.pairs == [("model", "current_plan"), ("model", "webster")]


@pytest.mark.parametrize(
    "changes",
    [
        {"case_file": "../fuera/case.json"},
        {"case_file": "C:/casos/case.json"},
        {"pairs": [["model", "model"]]},
        {"pairs": [["model", "median"]]},
        {"pairs": [["model", "current_plan"], ["model", "current_plan"]]},
        {"bundles": {"xgboost": "derivados/paquetes/demo/x"}},
        {"trainings": {"model": "derivados/entrenamientos/m"}},
        {"tolerances": {"delay": 2.0}},
        {"tolerances": {"delay": -1.0, "queue": 0.0, "stops": 0.0}},
        {"experiment_id": "con espacio"},
        {"scenarios": [scenario("V1", "G1"), scenario("V1", "G1")]},
        {"kind": "otro"},
    ],
    ids=[
        "sale-del-espacio",
        "ruta-absoluta",
        "par-consigo",
        "par-con-mediana",
        "par-repetido",
        "sin-modelo",
        "entrenamiento-faltante",
        "tolerancia-faltante",
        "tolerancia-negativa",
        "identificador-no-seguro",
        "escenario-repetido",
        "tipo-desconocido",
    ],
)
def test_an_invalid_experiment_file_is_rejected(tmp_path: Path, changes: dict[str, object]) -> None:
    path = tmp_path / "experimento.json"
    path.write_text(json.dumps(spec_data(**changes)), encoding="utf-8")
    with pytest.raises(EvaluacionError) as caught:
        read_experiment(path)
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_xgboost_pairs_need_its_bundle() -> None:
    with pytest.raises(ValueError, match="par no válido"):
        spec(
            bundles={"model": "derivados/paquetes/demo/m"},
            trainings={"model": "derivados/entrenamientos/m"},
            pairs=[["xgboost", "current_plan"]],
        )


def test_the_median_is_compared_when_it_has_its_own_bundle() -> None:
    read = spec(
        bundles={"model": "derivados/paquetes/demo/m", "median": "derivados/paquetes/demo/d"},
        trainings={"model": "derivados/entrenamientos/m", "median": "derivados/entrenamientos/d"},
        pairs=[["model", "median"], ["model", "current_plan"]],
    )
    assert read.pairs[0] == ("model", "median")


# --- QA18: el papel de cada escenario ------------------------------------------------------------

SPLIT = Split(
    split_id="split-demo",
    policy="prueba",
    seed=1,
    frozen=False,
    assignments=[
        Assignment(scenario_id="R1", group_id="G0", partition="train"),
        Assignment(scenario_id="V1", group_id="G1", partition="validation"),
        Assignment(scenario_id="T1", group_id="G2", partition="test"),
    ],
)


def test_validation_and_demonstration_scenarios_pass() -> None:
    check_roles(
        SPLIT, spec(scenarios=[scenario("V1", "G1"), scenario("D1", "D1", "demonstration")])
    )


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        (scenario("T1", "G2"), "development"),
        (scenario("R1", "G0"), "development"),
        (scenario("X9", "G9"), "development"),
        (scenario("T1", "G2", "demonstration"), "development"),
        (scenario("V1", "G1"), "final"),
    ],
    ids=[
        "prueba",
        "entrenamiento",
        "desconocido",
        "demostracion-en-la-particion",
        "final-con-validacion",
    ],
)
def test_a_scenario_out_of_its_role_is_a_split_leakage(entry: dict[str, Any], kind: str) -> None:
    with pytest.raises(EvaluacionError) as caught:
        check_roles(SPLIT, spec(scenarios=[entry], kind=kind))
    assert caught.value.code == ErrorCode.SPLIT_LEAKAGE


def test_a_final_comparison_takes_the_test_scenarios() -> None:
    check_roles(SPLIT, spec(scenarios=[scenario("T1", "G2")], kind="final"))


def test_the_family_must_be_the_one_of_the_split() -> None:
    with pytest.raises(EvaluacionError) as caught:
        check_roles(SPLIT, spec(scenarios=[scenario("V1", "OTRA")]))
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def write_files(tmp_path: Path, **changes: object) -> tuple[Path, Path]:
    experiment = tmp_path / "experimento.json"
    experiment.write_text(json.dumps(spec_data(**changes)), encoding="utf-8")
    protocol_path = tmp_path / "protocolo.json"
    protocol_path.write_text(json.dumps(protocol().model_dump(mode="json")), encoding="utf-8")
    return experiment, protocol_path


def test_a_seed_of_another_stage_stops_before_reading_the_case(tmp_path: Path) -> None:
    experiment, protocol_path = write_files(tmp_path, seeds=[4001, 201])
    with pytest.raises(EvaluacionError) as caught:
        prepare_experiment(tmp_path / "datos", experiment, protocol_path)  # sin caso ni datos
    assert caught.value.code == ErrorCode.SPLIT_LEAKAGE


def test_a_test_scenario_stops_before_reading_any_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Criterio 7 de F0: la prueba sigue cerrada. Se detiene antes de llamar a ``read_label``."""
    experiment, protocol_path = write_files(
        tmp_path, scenarios=[scenario("V1", "G1"), scenario("T1", "G2")]
    )

    class Fake:
        def __init__(self, **values: object) -> None:
            self.__dict__.update(values)

    dataset = Fake(case_id="demo", case_version="1.0.0", split_id="split-demo")
    read_labels: list[Path] = []

    def anything(*_args: object) -> object:
        return None

    def case(*_args: object) -> object:
        return Fake(case_id="demo", case_version="1.0.0")

    def stored_dataset(*_args: object) -> object:
        return Fake(dataset=dataset)

    def stored_split(*_args: object) -> object:
        return Fake(split=SPLIT)

    def label(folder: Path) -> object:
        read_labels.append(folder)
        return None

    patched: dict[str, object] = {
        "read_case": case,
        "read_case_order": anything,
        "prepare": anything,
        "read_dataset": stored_dataset,
        "read_split": stored_split,
        "read_label": label,
    }
    for name, value in patched.items():
        monkeypatch.setattr(evaluate_commands, name, value)
    with pytest.raises(EvaluacionError) as caught:
        prepare_experiment(tmp_path / "datos", experiment, protocol_path)
    assert caught.value.code == ErrorCode.SPLIT_LEAKAGE
    assert "T1" in caught.value.message
    assert read_labels == []


def test_the_protocol_must_be_the_one_named(tmp_path: Path) -> None:
    experiment, protocol_path = write_files(tmp_path, protocol_sha256="c" * 64)
    with pytest.raises(EvaluacionError) as caught:
        prepare_experiment(tmp_path / "datos", experiment, protocol_path)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


class _Fake:
    def __init__(self, **values: object) -> None:
        self.__dict__.update(values)


PACKAGE = "e" * 64


def _final(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, ExperimentSpec, Path]:
    """Una comparación final con su partición y su paquete simulados (sin archivos)."""
    experiment, protocol_path = write_files(
        tmp_path, kind="final", seeds=FINAL_SEEDS, scenarios=[scenario("T1", "G2")]
    )

    def stored_split(*_args: object) -> object:
        return _Fake(split=SPLIT)

    def stored_bundle(*_args: object) -> object:
        return _Fake(manifest=_Fake(bundle_id="bundle-demo", package_sha256=PACKAGE))

    monkeypatch.setattr(evaluate_commands, "read_split", stored_split)
    monkeypatch.setattr(evaluate_commands, "read_bundle", stored_bundle)
    return tmp_path / "datos", read_experiment(experiment), protocol_path


def _freeze(workspace: Path, kind: MilestoneKind, target: str, digest: str) -> None:
    column = {"protocol_frozen": "protocolo_id", "split_frozen": "particion_id"}.get(
        kind, "modelo_id"
    )
    ids: dict[str, Any] = dict.fromkeys(
        ("protocolo_id", "particion_id", "modelo_id", "experimento_id")
    )
    ids[column] = target
    publish_milestone(
        workspace,
        Milestone(
            hito_id=f"hito-{kind}",
            tipo=kind,
            registrado_en=datetime(2026, 11, 30, tzinfo=UTC),
            **ids,
            huella_objeto=digest,
            acta="docs/actas/hito.md",
            acta_sha256="a" * 64,
            commit_codigo=None,
            responsable="prueba",
            notas=None,
        ),
    )


def test_a_final_comparison_needs_a_frozen_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, spec_read, protocol_path = _final(tmp_path, monkeypatch)
    with pytest.raises(EvaluacionError) as caught:
        check_frozen(workspace, spec_read, protocol_path, cast("Any", None), None)
    assert caught.value.code == ErrorCode.PROTOCOL_NOT_FROZEN


def test_a_draft_protocol_frozen_by_milestone_lets_the_final_comparison_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEV26: el protocolo se congela por hito, con la huella de su archivo, sin tocarlo."""
    workspace, spec_read, protocol_path = _final(tmp_path, monkeypatch)
    _freeze(workspace, "protocol_frozen", spec_read.protocol_id, sha256_file(protocol_path))
    _freeze(workspace, "split_frozen", SPLIT.split_id, "b" * 64)
    _freeze(workspace, "model_frozen", "bundle-demo", PACKAGE)
    check_frozen(workspace, spec_read, protocol_path, cast("Any", None), None)


@pytest.mark.parametrize("missing", ["protocol_frozen", "split_frozen", "model_frozen"])
def test_each_milestone_is_needed_with_its_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    workspace, spec_read, protocol_path = _final(tmp_path, monkeypatch)
    hashes = {"protocol_frozen": sha256_file(protocol_path), "model_frozen": PACKAGE}
    targets = {
        "protocol_frozen": spec_read.protocol_id,
        "split_frozen": SPLIT.split_id,
        "model_frozen": "bundle-demo",
    }
    for kind, target in targets.items():
        digest = hashes.get(kind, "b" * 64)
        if kind == missing:
            if kind == "split_frozen":
                continue
            digest = "f" * 64  # otra huella: el objeto cambió después del hito
        _freeze(workspace, cast("MilestoneKind", kind), target, digest)
    with pytest.raises(EvaluacionError) as caught:
        check_frozen(workspace, spec_read, protocol_path, cast("Any", None), None)
    assert caught.value.code == ErrorCode.PROTOCOL_NOT_FROZEN


def test_a_development_comparison_needs_no_milestone(tmp_path: Path) -> None:
    experiment, protocol_path = write_files(tmp_path)
    check_frozen(tmp_path, read_experiment(experiment), protocol_path, cast("Any", None), None)


# --- la bitácora ---------------------------------------------------------------------------------


@pytest.fixture
def fake_sumo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[tuple[str, int]]:
    """Sin SUMO: el programa es una carpeta por plan y cada corrida se anota en la lista."""
    calls: list[tuple[str, int]] = []

    def publish(root: Path, _case: object, program: dict[str, float]) -> Path:
        folder = root / f"programa-{int(sum(program.values()))}"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def run_one(
        _setup: object, job: PlannedRun, seed: int, _program: Path, _sumo: Path
    ) -> RunRecord:
        calls.append((job.plan_key, seed))
        if job.plan_key == "p-falla":
            run = failed_seed_run(
                job.scenario_id, job.plan_key, seed, run_id="r", run_status="failed", reason="x"
            )
        else:
            run = measured(job.scenario_id, job.plan_key, seed)
        return RunRecord(run=run, inputs_dir=None, wall_s=1.5)

    def compile_program(_case: object, _map: object, plan: dict[str, float]) -> dict[str, float]:
        return dict(plan)

    monkeypatch.setattr(compare_runs, "compile_program", compile_program)
    monkeypatch.setattr(compare_runs, "publish_program", publish)
    monkeypatch.setattr(compare_runs, "_run_one", run_one)
    (tmp_path / "programas").mkdir()
    return calls


def setup_for(tmp_path: Path) -> RunSetup:
    nothing = cast("Any", None)
    return RunSetup(
        case=nothing,
        case_dir=tmp_path,
        network_map=nothing,
        scenarios={},
        routes=nothing,
        vehicle_types=nothing,
        protocol=nothing,
        policy=nothing,
        programs_root=tmp_path / "programas",
        inputs_root=tmp_path / "entradas",
        runs_root=tmp_path / "ejecuciones",
        sumo_options={},
        sumo=Path("sumo"),
    )


PLANS = [
    PlannedRun("E1", "p-a", {"s1": 30.0}),
    PlannedRun("E1", "p-a", {"s1": 30.0}),  # el mismo plan de dos alternativas: una vez
    PlannedRun("E1", "p-falla", {"s1": 40.0}),
]


def test_each_distinct_plan_runs_once_per_seed(tmp_path: Path, fake_sumo: list[Any]) -> None:
    journal = tmp_path / "bitacora.jsonl"
    records = simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1}, workers=2)
    assert sorted(fake_sumo) == [("p-a", 4001), ("p-a", 4002), ("p-falla", 4001), ("p-falla", 4002)]
    failed = [r.run for r in records if not r.run.measured]
    assert [(r.plan_key, r.run_status, r.reason) for r in failed] == [
        ("p-falla", "failed", "x"),
        ("p-falla", "failed", "x"),
    ]


def test_the_journal_resumes_without_repeating(tmp_path: Path, fake_sumo: list[Any]) -> None:
    journal = tmp_path / "bitacora.jsonl"
    first = simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1})
    fake_sumo.clear()
    with journal.open("a", encoding="utf-8") as stream:
        stream.write('{"type": "seed", "rec')  # el proceso murió al escribir esta línea
    second = simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1})
    assert fake_sumo == []
    assert second == first  # la corrida fallida sigue fallida: no se reintenta (D7)


def test_a_journal_of_another_comparison_is_rejected(tmp_path: Path, fake_sumo: list[Any]) -> None:
    journal = tmp_path / "bitacora.jsonl"
    simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1})
    with pytest.raises(EvaluacionError) as caught:
        simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 2})
    assert caught.value.code == ErrorCode.INPUT_SCHEMA


def test_a_damaged_journal_is_rejected(tmp_path: Path, fake_sumo: list[Any]) -> None:
    journal = tmp_path / "bitacora.jsonl"
    simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1})
    journal.write_text(journal.read_text(encoding="utf-8") + '{"type": "otro"}\n', "utf-8")
    with pytest.raises(EvaluacionError):
        simulate_plans(setup_for(tmp_path), PLANS, SEEDS, journal, {"id": 1})


def test_two_plans_with_the_same_key_are_rejected(tmp_path: Path, fake_sumo: list[Any]) -> None:
    plans = [PlannedRun("E1", "p-a", {"s1": 30.0}), PlannedRun("E1", "p-a", {"s1": 31.0})]
    with pytest.raises(EvaluacionError) as caught:
        simulate_plans(setup_for(tmp_path), plans, SEEDS, tmp_path / "b.jsonl", {"id": 1})
    assert caught.value.code == ErrorCode.INPUT_SCHEMA
    assert fake_sumo == []


# --- lo publicado y el informe (QA30) ------------------------------------------------------------


def test_a_published_comparison_is_read_back(tmp_path: Path) -> None:
    stored = read_comparison(publish_comparison(tmp_path))
    assert stored.content.experiment_id == "PRUEBA-01"
    assert stored.costs.mean_simulation_s == 1.5


def test_an_altered_comparison_is_not_read(tmp_path: Path) -> None:
    folder = publish_comparison(tmp_path)
    target = folder / CONTENT_FILE
    target.chmod(0o644)
    target.write_text(target.read_text(encoding="utf-8").replace("30.0", "29.0"), "utf-8")
    with pytest.raises(DomainError) as caught:
        read_comparison(folder)
    assert caught.value.code == ErrorCode.HASH_MISMATCH


def test_the_report_escapes_and_shows_everything(tmp_path: Path) -> None:
    folder = publish_comparison(tmp_path)
    result = report_comparison(tmp_path, folder, NOW)
    html = (result.folder / "informe.html").read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "estimador (= mediana)" in html
    assert "el ciclo no cabe" in html  # Webster no aplicable, con su motivo
    assert "Corridas que fallaron o faltan" in html
    assert "1 de 2" in html  # pares con valor de los considerados
    for title in ("Costo inicial", "Costo por consulta", "Costo de evaluación"):
        assert title in html
    assert "(estimado)" in html
    assert result.manifest.comparison_content_id == read_comparison(folder).manifest.content_id


def test_cli_rejects_more_than_four_workers(tmp_path: Path) -> None:
    experiment, protocol_path = write_files(tmp_path)
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "evaluate",
                "run",
                "--experiment",
                str(experiment),
                "--protocol",
                str(protocol_path),
                "--workers",
                "5",
            ]
        )
    assert caught.value.code == 2


def test_cli_report_of_a_missing_comparison_fails_with_its_code(tmp_path: Path) -> None:
    code = main(
        [
            "evaluate",
            "report",
            "--comparison",
            str(tmp_path / "derivados/comparaciones/demo/no-existe"),
            "--workspace",
            str(tmp_path),
        ]
    )
    assert code == 2


def test_the_same_figures_in_another_order_give_the_same_bytes() -> None:
    """Hallazgo del ensayo de F2: la corrida recién medida y la leída de la bitácora daban otra
    huella solo por el orden de las claves (total primero o accesos primero)."""
    fresh = measured("E1", "p-a", 4001)
    by_access = Measure(status="complete", value=12.0)
    first = fresh.model_copy(
        update={"measures": {"delay": {TOTAL: fresh.measures["delay"][TOTAL], "norte": by_access}}}
    )
    second = fresh.model_copy(
        update={"measures": {"delay": {"norte": by_access, TOTAL: fresh.measures["delay"][TOTAL]}}}
    )
    assert canonical_bytes(first) == canonical_bytes(second)

"""Ayudas de las pruebas de aprendizaje (DEV16): etiquetas sintéticas escritas a mano."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from semaforo.aprendizaje.model_selection import Proposal, SeedRecord, plan_key
from semaforo.aprendizaje.split_store import StoredSplit
from semaforo.referencias.label import Label, LabelManifest, Plan
from semaforo.trazabilidad.hashing import sha256_bytes

NOW = datetime(2026, 11, 19, 12, 0, 0, tzinfo=UTC)
PROTOCOL = "PROTOCOLO_DE_PRUEBA"
FIXED = {"s2": 3.0, "s3": 1.0, "s5": 3.0, "s6": 1.0}
SEEDS = [2001, 2002, 2003]


def write_label(  # noqa: PLR0913  (cada dato de la etiqueta sintética)
    root: Path,
    scenario_id: str,
    s1: float | None,
    s4: float = 20.0,
    *,
    protocol_id: str = PROTOCOL,
    name: str | None = None,
) -> Path:
    """Publica a mano una etiqueta sintética (sin búsqueda): ``s1`` vacío es ``no_reference``."""
    folder = root / (name or f"etiqueta_{scenario_id}_{protocol_id}")
    folder.mkdir(parents=True)
    plan = (
        None
        if s1 is None
        else Plan(
            slot_durations_s={"s1": s1, **FIXED, "s4": s4},
            cycle_s=s1 + s4 + sum(FIXED.values()),
            greens_s={"G1": s1, "G2": s4},
        )
    )
    label = Label(
        label_id=f"label-{scenario_id}-{protocol_id}",
        scenario_id=scenario_id,
        case_version="1.0.0",
        status="no_reference" if plan is None else "reference",
        plan=plan,
        search_run_id=f"search-{scenario_id}",
        protocol_id=protocol_id,
        candidate_count=1,
        simulation_count=1,
        evidence_status="fixture_only",
        reason="no_eligible_finalist" if plan is None else None,
    )
    files = {
        "label.json": (label.model_dump_json(indent=2) + "\n").encode(),
        "traza.json": b"{}\n",
        "cobertura.json": b"{}\n",
    }
    for file_name, data in files.items():
        (folder / file_name).write_bytes(data)
    manifest = LabelManifest(
        created_at=NOW,
        case_id="SYNTHETIC_DEMO",
        case_version="1.0.0",
        scenario_id=scenario_id,
        label_id=label.label_id,
        search_run_id=label.search_run_id,
        protocol_id=protocol_id,
        status=label.status,
        evidence_status="fixture_only",
        network_sha256=None,
        files={file_name: sha256_bytes(data) for file_name, data in files.items()},
    )
    (folder / "manifiesto.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return folder


def labels_for_all(root: Path, stored: StoredSplit, values: dict[str, float] | None = None) -> None:
    """Una etiqueta por escenario de la partición; ``s1`` = 30 + orden, salvo ``values``."""
    for number, assignment in enumerate(stored.split.assignments):
        scenario_id = assignment.scenario_id
        write_label(root, scenario_id, (values or {}).get(scenario_id, 30.0 + number))


def simulate(
    proposals: Sequence[Proposal],
    delay: Callable[[Proposal, int], float | None],
) -> list[SeedRecord]:
    """Semillas falsas: la demora la da ``delay`` (None = la semilla no cuenta)."""
    records: dict[tuple[str, str, int], SeedRecord] = {}
    for proposal in proposals:
        if not proposal.admissible or proposal.final_s is None:
            continue
        key = plan_key(proposal.final_s)
        for seed in SEEDS:
            value = delay(proposal, seed)
            records[(proposal.scenario_id, key, seed)] = SeedRecord(
                scenario_id=proposal.scenario_id,
                plan_key=key,
                seed=seed,
                run_id=f"run-{proposal.scenario_id}-{key}-{seed}",
                inputs_dir=None,
                run_status="succeeded",
                counted=value is not None,
                mean_delay_s=value,
                delay_is_lower_bound=False,
                mean_queue_veh=1.0,
                mean_stops=0.5,
                teleports=0,
                collisions=0,
                incident_class="clean" if value is not None else None,
                unfinished_share=0.0,
                problems=[] if value is not None else ["zone_incomplete"],
            )
    return list(records.values())

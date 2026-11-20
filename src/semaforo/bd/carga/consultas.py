"""Una consulta publicada como filas de la base (DEV18 F4; D4 de F0; HU14).

``query_unit`` lee la carpeta con ``read_query`` (huellas, contrato y coherencia con el manifiesto)
y da:

- ``aprendizaje.consultas``: una fila con la solicitud, el estado, la propuesta original, el plan
  final, los verdes, los tiempos por etapa y la versión de las reglas;
- ``aprendizaje.consulta_tramos``: una fila por tramo del caso, con lo que propuso el modelo
  (vacío en los fijos) y lo que quedó (vacío si no hubo plan);
- ``aprendizaje.consulta_reglas``: una fila por error o aviso de la respuesta, en su orden;
- ``simulacion.planes`` y ``plan_tramos``: el plan final, si lo hay.

Espera a su paquete (``aprendizaje.modelos``). Solo se publican solicitudes que cumplen su
contrato (``semaforo.estimacion.store``), así que todas traen sus datos de entrada.
"""

from collections.abc import Mapping
from pathlib import Path

from pydantic import ValidationError

from semaforo.bd.carga.modelo import DATA_ROOT, CargaError, Unit, read_file
from semaforo.bd.carga.planes import add_plan
from semaforo.dominio.case import Case
from semaforo.dominio.errors import ErrorCode
from semaforo.dominio.scenario import Request
from semaforo.estimacion.store import QUERY_MANIFEST, REQUEST_FILE, RESPONSE_FILE, read_query

__all__ = ["query_unit"]


def query_unit(workspace: Path, folder: str, cases: Mapping[tuple[str, str], Case]) -> Unit:
    """La unidad de una consulta publicada en ``datos/<folder>`` (ver el módulo).

    Raises:
        TrazabilidadError: si la carpeta no está completa o cambió.
        CargaError: INPUT_SCHEMA si falta el caso, la solicitud no cumple su contrato o el plan no
            tiene los tramos del caso; HASH_MISMATCH si un archivo cambió mientras se leía.
    """
    stored = read_query(workspace / folder)
    manifest_record, _ = read_file(workspace, DATA_ROOT, f"{folder}/{QUERY_MANIFEST}", "manifest")
    files = stored.manifest.files
    request_record, request_bytes = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{REQUEST_FILE}",
        "request",
        expected=files[REQUEST_FILE],
        manifest=manifest_record.artifact_id,
    )
    response_record, _ = read_file(
        workspace,
        DATA_ROOT,
        f"{folder}/{RESPONSE_FILE}",
        "response",
        expected=files[RESPONSE_FILE],
        manifest=manifest_record.artifact_id,
    )
    response = stored.response
    key = (response.case_id, response.case_version)
    if key not in cases:
        raise CargaError(ErrorCode.INPUT_SCHEMA, f"falta el caso {response.case_id}", folder)
    case = cases[key]
    try:
        request = Request.model_validate_json(request_bytes)
    except ValidationError as error:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA, "la solicitud no cumple su contrato", REQUEST_FILE
        ) from error
    if request.request_id != response.request_id:
        raise CargaError(
            ErrorCode.INPUT_SCHEMA, "la solicitud no es la de la respuesta", REQUEST_FILE
        )
    # Una solicitud de otro caso o versión se registra: es lo que se rechazó (invalid_input). La
    # fila queda con el caso de la respuesta, que es el que existe en la base; la solicitud
    # original sigue en su archivo.
    other_case = (request.case_id, request.case_version) != key
    if other_case and response.status != "invalid_input":
        raise CargaError(
            ErrorCode.INPUT_SCHEMA,
            "la solicitud es de otro caso y la respuesta no la rechazó",
            REQUEST_FILE,
        )

    unit = Unit(key=f"consulta:{folder}", kind="query")
    for record in (manifest_record, request_record, response_record):
        unit.add_file(record)
    if response.model_id is not None:
        unit.need(
            "aprendizaje.modelos",
            {"modelo_id": response.model_id},
            f"falta el paquete {response.model_id}",
        )
    plan = response.plan
    plan_id = (
        None
        if plan is None
        else add_plan(unit, case, plan.slot_durations_s, response_record, cycle_s=plan.cycle_s)
    )
    ids = {"request_id": response.request_id}
    unit.add(
        "aprendizaje.consultas",
        {
            **ids,
            "caso_id": response.case_id,
            "caso_version": response.case_version,
            "modelo_id": response.model_id,
            "escenario_id": None,
            "origen": request.origin,
            "inicio_observacion": request.observation_start,
            "fin_observacion": request.observation_end,
            "fuentes": list(request.source_ids),
            "demanda": [row.model_dump(mode="json") for row in request.demand],
            "estado": response.status,
            "duraciones_originales_s": response.original_variable_durations_s,
            "plan_id": plan_id,
            "verdes_s": None if plan is None else dict(plan.greens_s),
            "tiempos_ms": dict(response.duration_ms),
            "version_reglas": response.rules_version,
        },
        response_record,
    )
    original = response.original_variable_durations_s or {}
    for slot in case.slots:
        unit.add(
            "aprendizaje.consulta_tramos",
            {
                **ids,
                "caso_id": response.case_id,
                "caso_version": response.case_version,
                "tramo_id": slot.id,
                "duracion_original_s": original.get(slot.id),
                "duracion_final_s": None if plan is None else plan.slot_durations_s[slot.id],
            },
            response_record,
        )
    for order, error in enumerate(response.errors):
        unit.add(
            "aprendizaje.consulta_reglas",
            {
                **ids,
                "orden": order,
                "codigo": error.code,
                "campo": error.field,
                "mensaje": error.message,
                "artefacto_referido": error.artifact_id,
            },
            response_record,
        )
    return unit

"""Lectura de la configuración de calibración de un caso (``calibracion.json``; DEV23 F1).

Se trata como no confiable, igual que el orden de ajuste: límite de tamaño, sin seguir enlaces,
UTF-8, sin claves repetidas ni ``NaN``. Que sirva para el caso (clases, grupos de verde y accesos
que existen) lo comprueba ``calibration_issues``.
"""

from pathlib import Path

from pydantic import ValidationError

from semaforo.caso.errors import CasoError, ErrorCode
from semaforo.caso.json_input import read_json
from semaforo.dominio.calibration import CalibrationConfig
from semaforo.dominio.case import Case

__all__ = ["CALIBRATION_FILE", "calibration_issues", "read_calibration"]

CALIBRATION_FILE = "calibracion.json"
MAX_CALIBRATION_BYTES = 64 * 1024


def read_calibration(case_path: Path) -> CalibrationConfig:
    """La configuración de calibración de la carpeta del caso.

    Raises:
        CasoError: PATH_NOT_ALLOWED si es un enlace; INPUT_SCHEMA si no existe, no se puede leer
            o no cumple la estructura.
    """
    path = case_path.parent / CALIBRATION_FILE
    data = read_json(path, "calibración", MAX_CALIBRATION_BYTES)
    try:
        return CalibrationConfig.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise CasoError(
            ErrorCode.INPUT_SCHEMA,
            f"la calibración no es válida en {where or 'el archivo'}: {first['msg']}",
            CALIBRATION_FILE,
        ) from None


def calibration_issues(case: Case, config: CalibrationConfig) -> list[str]:
    """Problemas de la configuración frente al caso, o lista vacía."""
    issues: list[str] = []
    if (config.case_id, config.case_version) != (case.case_id, case.case_version):
        issues.append("la calibración es de otro caso o versión")
    classes = set(case.vehicle_classes)
    issues.extend(
        f"la clase {p.vehicle_class!r} no existe en el caso"
        for p in config.parameters
        if p.vehicle_class not in classes
    )
    groups = {g.id for g in case.green_groups}
    approaches = {m.approach_id for m in case.movements}
    for point in config.queue_points:
        if point.green_group not in groups:
            issues.append(f"el grupo {point.green_group!r} no existe en el caso")
        if point.approach_id not in approaches:
            issues.append(f"el acceso {point.approach_id!r} no existe en el caso")
    return issues

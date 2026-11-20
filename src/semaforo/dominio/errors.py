"""Errores de dominio con códigos estables, compartidos por todos los módulos."""

from enum import StrEnum


class ErrorCode(StrEnum):
    """Códigos estables de error, para que la CLI los traduzca a un código de salida.

    INPUT_SCHEMA, OUTPUT_INVALID, HASH_MISMATCH, SIM_FAILED y SIM_TIMEOUT figuran en la lista de
    códigos de dominio del diseño técnico. PATH_NOT_ALLOWED, RUN_EXISTS y DEPENDENCY_MISSING los
    añade DEV00: rutas fuera de la carpeta permitida o enlaces, una ejecución que ya existe o que
    otro proceso está escribiendo, y una dependencia externa (SUMO) que no se encuentra.
    OUT_OF_DOMAIN y MODEL_INCOMPATIBLE (también del diseño técnico) llegan con el paquete del
    modelo (DEV17): una demanda fuera de los límites del caso, y un paquete hecho para otro caso,
    otras reglas u otro orden de entradas y salidas. PROTOCOL_NOT_FROZEN (también del diseño):
    congelar un modelo cuyo protocolo no está congelado. SPLIT_LEAKAGE (también del diseño): datos
    o semillas de una etapa que se cuelan en otra (DEV20: una semilla de la comparación que ya es
    de búsqueda, finalistas o prueba final).
    """

    INPUT_SCHEMA = "INPUT_SCHEMA"
    OUTPUT_INVALID = "OUTPUT_INVALID"
    HASH_MISMATCH = "HASH_MISMATCH"
    SIM_FAILED = "SIM_FAILED"
    SIM_TIMEOUT = "SIM_TIMEOUT"
    PATH_NOT_ALLOWED = "PATH_NOT_ALLOWED"
    RUN_EXISTS = "RUN_EXISTS"
    DEPENDENCY_MISSING = "DEPENDENCY_MISSING"
    OUT_OF_DOMAIN = "OUT_OF_DOMAIN"
    MODEL_INCOMPATIBLE = "MODEL_INCOMPATIBLE"
    PROTOCOL_NOT_FROZEN = "PROTOCOL_NOT_FROZEN"
    SPLIT_LEAKAGE = "SPLIT_LEAKAGE"


class DomainError(Exception):
    """Error de dominio con estado y motivo: lleva un código estable y el campo afectado."""

    def __init__(self, code: ErrorCode, message: str, field: str | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.field = field

"""Líneas legibles con todos los problemas de un error de validación.

Los errores de caso, escenario y especificación llevan todos sus problemas en ``issues``; el
mensaje solo nombra el primero. La CLI imprime el resto con esto. Otros errores con una lista
``issues``; los de importación de aforos y de planillas (DEV22) dicen la línea del archivo.
"""

from semaforo.datos.importer import CountIssue
from semaforo.dominio.case import CaseIssue
from semaforo.dominio.errors import DomainError

__all__ = ["issue_lines"]


def issue_lines(error: DomainError) -> list[str]:
    """Una línea por problema (``- REGLA campo: motivo`` o ``- línea N campo: motivo``).

    Vacío si el error no lleva problemas.
    """
    lines: list[str] = []
    for issue in getattr(error, "issues", ()):
        if isinstance(issue, CaseIssue):
            field = "" if issue.field is None else f" {issue.field}"
            lines.append(f"- {issue.rule_id}{field}: {issue.message}")
        elif isinstance(issue, CountIssue):
            where = "archivo" if issue.line is None else f"línea {issue.line}"
            field = "" if issue.field is None else f" {issue.field}"
            lines.append(f"- {where}{field}: {issue.message}")
    return lines

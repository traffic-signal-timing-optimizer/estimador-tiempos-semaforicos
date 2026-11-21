"""Tipos de vehículo de un candidato de calibración (DEV23 F1).

Un candidato cambia algunos atributos de algunas clases. Lo demás de ``tipos.json`` queda igual,
así que el resto de la simulación (rutas, programa, demanda) es idéntico entre candidatos.
"""

from collections.abc import Mapping

from semaforo.simulacion.demand_inputs import VehicleTypes

__all__ = ["apply_candidate"]


def apply_candidate(base: VehicleTypes, candidate: Mapping[tuple[str, str], float]) -> VehicleTypes:
    """``base`` con los valores del candidato, por (clase, atributo).

    Raises:
        KeyError: si el candidato nombra una clase que ``base`` no tiene.
    """
    types = dict(base.types)
    for (vehicle_class, attribute), value in candidate.items():
        current = types[vehicle_class]
        attributes = dict(current.attributes) | {attribute: value}
        types[vehicle_class] = current.model_copy(update={"attributes": attributes})
    return base.model_copy(update={"types": types})

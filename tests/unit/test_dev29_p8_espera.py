"""P8 espera a que PostgreSQL termine las conexiones ya cerradas (DEV29 F1 b; acta de F0, §3).

Sin base: una conexión falsa responde cuántas conexiones hay, y el reloj y la espera son falsos.

- si la conexión que se cierra desaparece a tiempo, P8 sigue (cuenta 0);
- si sigue abierta pasados 10 s, P8 se detiene igual que antes (cuenta mayor que 0);
- sin conexiones no espera nada.
"""

from semaforo.app.bd_reconstruir import SETTLE_S, settled_connections


class FakeAdmin:
    """Devuelve, en cada consulta, la siguiente cuenta de conexiones (la última se repite)."""

    def __init__(self, counts: list[int]) -> None:
        self.counts = counts
        self.queries = 0

    def execute(self, _query: str, _params: object) -> "FakeAdmin":
        self.queries += 1
        return self

    def fetchone(self) -> tuple[int]:
        index = min(self.queries, len(self.counts)) - 1
        return (self.counts[index],)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def run(counts: list[int]) -> tuple[int, FakeAdmin, FakeClock]:
    admin, clock = FakeAdmin(counts), FakeClock()
    found = settled_connections(
        admin,  # pyright: ignore[reportArgumentType]
        ["semaforo", "semaforo_candidata_x"],
        sleep=clock.sleep,
        clock=clock,
    )
    return found, admin, clock


def test_a_connection_that_is_ending_lets_p8_go_on() -> None:
    found, admin, clock = run([1, 1, 0])
    assert found == 0
    assert admin.queries == 3
    assert sum(clock.waits) < 1


def test_a_connection_that_stays_open_still_stops_p8() -> None:
    found, admin, clock = run([1])
    assert found == 1
    assert SETTLE_S <= clock.now < SETTLE_S + 1
    assert admin.queries > 1


def test_without_connections_it_does_not_wait() -> None:
    found, admin, clock = run([0])
    assert (found, admin.queries, clock.waits) == (0, 1, [])

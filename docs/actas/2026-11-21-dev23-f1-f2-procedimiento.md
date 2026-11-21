Escrito para: el Product Owner, que revisa lo hecho en DEV23 F1 y F2 antes del ensayo de F3.

# Acta 2026-11-21: DEV23 · F1 y F2 (reglas y procedimiento de calibración)

**Orden del PO:** «ok empieza» F1 a F3, con D1 a D9 aprobadas. El desempeño se compara por **cola**, porque el software no da tiempos por vehículo, y la red se mantiene como está (sección 6 del acta de F0).

## 1. F1: las reglas

| Pieza | Qué hace | Dónde |
|---|---|---|
| Parámetros y candidatos (D2, D3) | Tabla de parámetros con rango, valor inicial y fuente. Los candidatos salen por **hipercubo latino**: cada rango se parte en tantos tramos como candidatos y cada candidato cae en un tramo distinto. El candidato 0 son los valores iniciales. Se repite igual con la misma semilla | `src/semaforo/dominio/calibration.py` |
| Error y puntuación (D4) | Volumen: error relativo por movimiento y periodo; el GEH se informa como dato aparte, sin umbral. Cola: error absoluto en vehículos. Puntuación = promedio con pesos (iguales, fijados antes), con la cola dividida entre 10 vehículos. Sin alguna medida con peso no hay puntuación | Igual |
| Puerta ENT2 (D5, D6, QA12) | Se bloquea, diciendo la causa, si se ajustó con un día que no es de ajuste, si un día está en los dos grupos, si la comprobación no tiene volúmenes o cola, o si no hay criterios congelados. No cumplir las tolerancias **no** bloquea: se declara (03 Pruebas, «Puerta ENT2») | Igual |
| Configuración del caso | `datos/casos/caso-001/calibracion.json`. Tiene los 8 parámetros de D2 (autos y motos), 30 candidatos, las semillas de SUMO 101, 202 y 303, pesos iguales y qué grupo de verde sirve a cada acceso: L7 `jp_este_oeste`, L5 `jp_oeste_este_recto`, L1 `frutales_sur` y L3 `frutales_norte`. Los grupos **se dedujeron de los enlaces del semáforo, no se supusieron** | Lector en `src/semaforo/caso/calibration_file.py` |
| Colas observadas | Hoja nueva **«Colas»** en `aforos_frutales.xlsx`: video, ciclo, línea de entrada, fin del rojo, vehículos detenidos y si la cola sale de la imagen. Un ciclo cuya cola sale de la imagen no entra al promedio y se informa aparte. Con el inventario, cada fin de rojo se pasa a hora de Lima y se asigna a su periodo de aforo | `src/semaforo/datos/queue_observations.py` |
| Lo mismo en SUMO | **Volumen:** vehículos que dejan el carril de entrada de su movimiento dentro del periodo. **Cola:** detenidos del acceso en el instante en que empieza el verde de su grupo, con el umbral de la cola de DEV19. Límite declarado: un vehículo teletransportado cuenta como cruce; el resultado dice cuántos teletransportes hubo | `src/semaforo/evaluacion/calibration_metrics.py` |
| Tipos de vehículo | SUMO admite ahora `tau`, `sigma` y `speedFactor`. Al ir al final de la lista, los tipos de antes escriben el mismo XML. `sigma` debe ir de 0 a 1 | `src/semaforo/simulacion/demand_inputs.py` |

## 2. F2: el procedimiento

- **`calibrate observations`:** arma lo observado de los días de ajuste **o** de comprobación. Usa los aforos publicados, la hoja de colas, el inventario y el reparto de días congelado de DEV22. Solo entran los periodos completos de los días del grupo pedido.
- **`calibrate run`:** simula cada candidato en cada periodo y con cada semilla. Para eso reutiliza el camino de siempre: preparar las entradas, correr SUMO y medir.
  - Anota cada intento en una **bitácora**: si el proceso se corta, sigue donde quedó.
  - Publica **todos** los candidatos y, aparte, los tipos del mejor (`tipos_calibrados.json`).
  - **Un candidato con una semilla fallida no puede ganar** (sin reemplazo, como en DEV20).
  - **Con observaciones de comprobación, el comando se niega** (`SPLIT_LEAKAGE`).
- Los movimientos no contados en campo (M10, M18 y M19) se simulan sin demanda. Es una limitación de los datos.

## 3. Pruebas

- **DEV23 F1:** 15 pruebas, en `tests/unit/test_dev23_calibracion.py`. Cubren:
  - el hipercubo;
  - las reglas de la configuración;
  - el GEH y los errores;
  - la puerta ENT2 abierta y bloqueada con su causa;
  - las colas asignadas a periodos;
  - los inicios de verde del programa;
  - la cola en la serie;
  - los cruces contados en una FCD pequeña.
- **DEV23 F2:** 5 pruebas sin SUMO, en `tests/unit/test_dev23_procedimiento.py`. Cubren:
  - el escenario de cada periodo;
  - la puntuación de un candidato;
  - la semilla fallida que lo deja fuera;
  - la negativa con comprobación;
  - las observaciones armadas solo con los días del grupo, desde las publicaciones de DEV22.
- **Se cambiaron a propósito dos pruebas antiguas** de `test_demand_inputs.py`, que usaban `sigma` como ejemplo de atributo no admitido. Ahora lo es.
- **Batería `tests/unit` y `tests/security`:** 5 712 pasan y 1 se omite (la de siempre en Windows). Registro en `datos/evidencia/dev23-f1/puerta_codigo.log`. ruff y pyright, sin errores.
- **Commit `ee3848c`.**

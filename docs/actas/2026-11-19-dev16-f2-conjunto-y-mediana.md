Escrito para: el Product Owner (qué quedó listo y qué falta decidir) y el equipo técnico (con qué se sigue en F3).

# DEV16 F2: conjunto de desarrollo y mediana

- **Fecha:** 2026-11-19
- **Orden del PO:** «Ejecuta F2» (2026-11-19)
- **Modelo:** Opus. F0 indicaba Sonnet para F2; se ejecutó con el modelo de la sesión, que no baja el control.
- **Rama:** `punto_de_retorno`. Sin push.

## 1. Qué pedía F2 (acta de F0) y qué quedó

| Entregable | Estado | Dónde |
|---|---|---|
| Conjunto de entrenamiento desde la vista de desarrollo (D22) | hecho | `src/semaforo/aprendizaje/dataset.py`; `datos/derivados/conjuntos/caso-001/20261119T053015Z_5b3a6aac/` |
| Entradas de D11: (a) vector y (b) resumen por tramo verde | hecho | `src/semaforo/aprendizaje/features.py` |
| Salidas de D12: un valor por tramo variable, en el orden del caso | hecho | t1, t3, t5 y t7, leídos de `case.json` |
| Mediana (D13) | hecho | `src/semaforo/aprendizaje/train.py`; `datos/derivados/entrenamientos/caso-001/20261119T053015Z_2a9fb44b/` |
| QA19 para la mediana | hecho: 26 pruebas | `tests/unit/test_qa19_dataset_y_mediana.py` |

Código: commits `a981984` (módulos y pruebas) y `6683ecb` (script `scripts/dev16_mediana.py`). Los datos se produjeron con el código ya confirmado: el registro del entrenamiento dice `commit 6683ecb`, `code_modified false`. Así se cumple la observación 1 del cierre de F1.

## 2. El conjunto

`dataset-18b0bc456b6a0d84`, partición `split-3db09ef1da43c93a`, protocolo `CASO001_DEV16_DESARROLLO_V2`.

| | Filas |
|---|---|
| Entrenamiento con referencia | 23 |
| Validación con referencia | 8 |
| Excluidas, con su motivo | 1: P4-N080 (entrenamiento), `no_eligible_finalist` |
| Prueba | 0: no está en el conjunto |

**Entradas (119):**
- **Vector (115):** por cada uno de los 23 movimientos, su flujo y la proporción de bus, moto, auto y camión, en el orden de `case.json`.
- **Resumen (4):** el flujo que atiende cada tramo variable, sumando los movimientos con verde en ese tramo según los estados de `case.json`.

| Tramo | Movimientos con verde |
|---|---|
| t1 | 12 |
| t3 | 7 |
| t5 | 8 |
| t7 | 4 |

Nada de esto está escrito en el código para este cruce: sale del caso, así que sirve para cualquier otro cruce con su `case.json`.

**Cómo no se lee la prueba:**
- De cada etiqueta se lee primero solo su manifiesto, para saber a qué escenario pertenece. El contenido (`label.json`) se abre y se verifica solo si el escenario es de entrenamiento o de validación.
- Las pruebas alteran, rompen o borran una etiqueta de la prueba y comprueban que el conjunto sale idéntico, con la misma huella. Es la parte de QA15 que le toca al conjunto.
- La otra mitad de QA15 (el modelo de XGBoost y la selección) queda para F3 y F4.

## 3. La mediana

| Tramo | Mediana | Límites del caso | Error medio en entrenamiento |
|---|---|---|---|
| t1 | 86 s | 30 a 110 s | 13,96 s |
| t3 | 34 s | 15 a 60 s | 7,30 s |
| t5 | 42 s | 25 a 70 s | 7,91 s |
| t7 | 16 s | 5 a 30 s | 6,04 s |
| Todos | | | 8,80 s |

- **Ciclo:** 202 s (los 4 verdes más 24 s de tramos fijos). El caso admite de 120 a 240 s.
- **Grupos de verde:** t1+t2+t3 = 125 s (admite de 50 a 175 s) y t5+t6+t7 = 63 s (admite de 35 a 105 s). La propuesta cumple el caso sin corregir nada.
- **Solo entrenamiento:** la mediana usa solo las 23 filas de entrenamiento. Las 8 de validación quedan para F4; una prueba cambia la validación y comprueba que la mediana no cambia.
- **Repetible:** entrenar dos veces da el mismo `modelo.json`, byte a byte (D16). Se volvió a comprobar con los datos reales: huella `3b28963515fe7f6d26ec0a02eaff68347d20aa824ad09e1c4a924506b9b2b4fb`.
- **Dos archivos:** `modelo.json` solo depende de los datos. `entrenamiento.json` guarda lo que cambia de una vez a otra (fecha, duración, equipo, commit) y el error en entrenamiento.
- **El error en entrenamiento no es el criterio de selección.** El tercer criterio es la demora en SUMO con validación (D17, F4). Se registra porque lo pide QA19.

## 4. Decisiones de ejecución

| # | Decisión | Motivo |
|---|---|---|
| E1 | Un movimiento con flujo 0 no trae composición. Sus 4 proporciones valen 0 | SCEN-C03 solo permite omitir la composición cuando no hay vehículos. No es un dato faltante, así que no es imputar (documento 01). Tres movimientos (M10, M18 y M19) tienen flujo 0 en los 40 escenarios. Con flujo positivo y sin composición, sigue siendo error |
| E2 | Una clase que no aparece en una composición que suma 1 tiene proporción 0 | Se deduce de la suma, no se estima. Una clase ajena al caso o una suma distinta de 1 es error |
| E3 | El empaquetado del modelo (`aprendizaje.modelos`, formato de ADR08) no se hace en F2 | ADR08 lo asigna a DEV17. F2 publica el modelo como archivo con huella, igual que todo lo demás en `datos/derivados/` |
| E4 | El gráfico AT1 se regeneró | `aprendizaje` ahora lee `referencias` (las etiquetas). Es una dependencia permitida por ADR01: 42 dependencias, ninguna prohibida |

## 5. Lo que queda pendiente

1. **La base de datos aún no carga el conjunto ni el entrenamiento.** Las tablas existen (`aprendizaje.conjuntos`, `conjunto_etiquetas`, `entrenamientos` y `metricas_modelo`), pero el cargador todavía no lee `derivados/conjuntos` ni `derivados/entrenamientos`. D10 pide todo a la base. Propuesta: agregarlo en F4, cuando existan los dos candidatos y la selección, con una sola extensión del cargador y una sola carga y conciliación (unas 3 horas). Si el PO prefiere cargarlo ya, se hace antes de F3.
2. **QA15 completo** (modelo y selección iguales con la prueba alterada): F3 y F4.
3. **Factibilidad tras la corrección de DEV13** de las propuestas de validación: F4 (D17, criterio 1).

## 6. Pruebas

- 26 pruebas nuevas de QA19 y del conjunto.
- 4 945 pruebas unitarias pasan (1 omitida, que es propia de otro sistema operativo).
- ruff y pyright, sin errores.

## 7. Siguiente

F3 (Opus, según F0): instalar y fijar XGBoost desde el PyPI oficial con una prueba de instalación, validación cruzada de las 12 configuraciones solo con entrenamiento, modelo en JSON y prueba de reproducibilidad. Espera la orden del PO.

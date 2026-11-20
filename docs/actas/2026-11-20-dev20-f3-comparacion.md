Escrito para: el Product Owner (qué salió de la comparación y cómo leerlo) y el equipo técnico (cifras, denominadores y evidencia).

# DEV20 F3: comparación de desarrollo

- **Fecha:** 2026-11-20
- **Orden del PO:** «si, confirmo P1 a P4, borra las carpetas y sigue con F3» (2026-11-20).
- **Modelo:** Opus.
- **Rama:** `punto_de_retorno`. Sin push.
- **Código:** el de `75fc924`, sin cambios. Esta fase no tocó el código.
- **Datos:** sintéticos. **Es una comparación de desarrollo, no la prueba final.**

## 1. En pocas palabras

- **Las 468 simulaciones terminaron**, sin ningún fallo.
- **El estimador (la mediana), XGBoost y la búsqueda tienen menos demora que el plan vigente.** La ventaja va de 23 a 29 s por vehículo en promedio, y en los tres casos el intervalo queda entero por debajo de cero.
- **Entre el estimador, XGBoost y la búsqueda no se puede decir quién es mejor.** Las diferencias entre ellos son de 6 s o menos, y sus intervalos cruzan el cero.
- **Webster no aplica en ninguno de los 9 escenarios.** En todos da un ciclo menor que los 120 s que admite el caso. Queda como «no aplicable» en todas las tablas.
- **Cómo leerlo:**
  - estos escenarios de validación ya sirvieron para elegir el modelo en DEV16;
  - la mediana propone **el mismo plan en todos los escenarios**, porque no cambia con la demanda: su ventaja sobre el plan vigente viene de ser **otro plan fijo**, no de adaptarse;
  - la respuesta de la tesis se da en DEV26, con la prueba cerrada hasta entonces.

## 2. Qué se corrió

- **Archivo:** `configs/experimentos/dev20-desarrollo-01.json`.
  - 8 familias de validación de DEV16, más ESC-SINT-001 como demostración;
  - semillas 4001 a 4013;
  - protocolo `CASO001_DEV16_DESARROLLO_V2`;
  - regla `selection-1.2.0`.
- **Valores confirmados por el PO (P1 a P4):**
  - tolerancia de demora de 2 s; de cola y detenciones, 0;
  - los 6 pares de la sección 4;
  - para ESC-SINT-001, la etiqueta del piloto con regla C, que sale de **otro protocolo** (el del piloto de DEV14).
- **Planes:** 45, es decir, 5 alternativas en 9 escenarios. Son **36 distintos**: 9 Webster no aplican y la mediana repite el mismo plan en los 9 escenarios. Con 36 planes por 13 semillas salen **468 simulaciones**. Duraron unos 25 minutos, 4 a la vez.
- **Antes de lanzar:** 5,9 GB de memoria libre, 374 GB de disco y ningún SUMO abierto.
- **Consultas de DEV18 publicadas:** 18, con el prefijo `DEV20-DESARROLLO-01-`.
- **Resultado:** `datos/derivados/comparaciones/caso-001/20261120T142910Z_f8262afd/`.
  - huella `f8262afda9b2c1dd5165ee4476e798152a7e51a77f5840306e2e241b642f70ae`;
  - al publicarlo de nuevo desde la bitácora, la huella salió igual, sin simular nada más.
- **Informe:** `datos/reportes/comparaciones/caso-001/20261120T142927Z_f8262afd/informe.html`.

## 3. Cohorte e incidentes (QA25)

Cada alternativa tiene 117 semillas, es decir, 9 escenarios por 13 semillas. Las cuatro alternativas tienen 129 883 vehículos pedidos.

| Alternativa | Terminados | Sin terminar | No insertados | Semillas censuradas | Limpias | Incidente aislado | Colapso |
|---|---|---|---|---|---|---|---|
| Estimador (= mediana) | 129 883 | 0 | 0 | 0 | 85 | 10 | 22 |
| XGBoost | 129 883 | 0 | 0 | 0 | 90 | 6 | 21 |
| Plan vigente | 129 736 | **147** | 0 | **3** | 76 | 11 | **30** |
| Búsqueda | 129 882 | 1 | 0 | 1 | 82 | 14 | 21 |
| Webster | No aplica en ningún escenario | | | | | | |

- **Censuradas:** son las 4 semillas que quedaron con vehículos sin terminar. Cuentan con su cota inferior y quedan marcadas (regla C, QA26).
- **Colapsos:** son frecuentes en las cuatro alternativas, entre 18 % y 26 % de las semillas. Ya se había visto que el escenario de SUMO es sensible a la semilla (DEV16). Entran en las medias, no se descartan.

## 4. Diferencias (D6)

- **Cómo se calculan:** media por familias (las 9 con el mismo peso) e intervalo del 95 % remuestreando familias 2 000 veces, con semilla 20.
- **Cómo leer el signo:** una diferencia negativa significa que **A tiene menos que B**.
- **Pares sin valor:** ninguno, salvo los de Webster. Los 117 pares de Webster son «falta un lado».

**Demora (s/veh):**

| A − B | Diferencia media | Intervalo 95 % | Semillas: gana A / gana B / iguales / no se sabe |
|---|---|---|---|
| Estimador − plan vigente | **−22,8** | −43,7 a −4,7 | 79 / 24 / 14 / 0 |
| XGBoost − plan vigente | **−28,4** | −56,0 a −6,7 | 99 / 17 / 1 / 0 |
| Búsqueda − plan vigente | **−29,2** | −58,9 a −6,3 | 94 / 21 / 1 / 1 |
| Estimador − búsqueda | +6,4 | −8,3 a +20,8 | 30 / 75 / 11 / 1 |
| Estimador − XGBoost | +5,6 | −8,0 a +19,5 | 20 / 85 / 12 / 0 |
| Estimador − Webster | — | — | 117 sin comparar: Webster no aplica |

**Cola (veh):**
- estimador menos plan vigente: −12,0, con intervalo de −21,6 a −4,2;
- XGBoost menos plan vigente: −14,5;
- búsqueda menos plan vigente: −16,8.

**Detenciones por vehículo:** el estimador tiene −0,07 frente al plan vigente, con intervalo de −0,15 a +0,01, que cruza el cero.

El desglose por acceso está en el informe (QA27).

**Demora media por escenario (s/veh, promedio simple de las 13 semillas):**

| Escenario | Estimador | XGBoost | Plan vigente | Búsqueda |
|---|---|---|---|---|
| P1-N085 | 66,4 | 77,1 | 80,9 | 96,2 |
| P1-N095 | 82,6 | 77,1 | 120,1 | 106,5 |
| P1-N100 | 89,1 | 117,9 | 112,5 | 104,8 |
| P2-N070 | 66,3 | 55,1 | 69,5 | 61,1 |
| P2-N095 | 154,1 | 116,9 | 218,8 | 121,3 |
| P3-N055 | 58,8 | 40,5 | 54,0 | 43,8 |
| P3-N075 | 93,7 | 61,3 | 75,3 | 65,3 |
| P4-N075 | 67,6 | 87,6 | 76,1 | 49,3 |
| ESC-SINT-001 | 108,5 | 103,4 | 184,9 | 81,0 |

**Observación:** la búsqueda no siempre sale primera con las semillas nuevas. En P1-N085 y P1-N095 queda detrás del estimador. Sus etiquetas se eligieron con las semillas de finalistas (2001 a 2013) y con una regla que tolera hasta 3 colapsos de 13. Con otras semillas, el mismo plan puede colapsar más o menos. Es lo que D3 buscaba medir con semillas nuevas.

## 5. Error de los verdes (I13), frente a la etiqueta de búsqueda

| Modelo | Momento | Escenarios | Error del ciclo | Error por verde (s) |
|---|---|---|---|---|
| Estimador | antes y después de corregir | 9 de 9 | 21,3 s | de 6,0 (Frutales sur) a 15,7 (JP oeste-este recto) |
| XGBoost | antes de corregir | 9 de 9 | 22,2 s | de 6,7 a 17,7 |
| XGBoost | después de corregir | 9 de 9 | 22,7 s | de 6,7 a 18,0 |

## 6. Costos (I14), por separado

| Etapa | Estimador | XGBoost | Plan vigente | Webster | Búsqueda |
|---|---|---|---|---|---|
| Inicial | Etiquetas de entrenamiento: 3 726 simulaciones, tiempo no registrado. Entrenamiento: 0,001 s | Las mismas etiquetas. Entrenamiento: 4,9 s | 0 | 0 | 1 411 simulaciones de búsqueda de estos 9 escenarios: **unas 4 h estimadas** (10,4 s por simulación) |
| Por consulta | 6,5 ms en frío y 0,8 ms en caliente | 0,68 s en frío y 2,0 ms en caliente | lectura | fórmula | — |
| Evaluación en SUMO | 117 simulaciones, 1 217 s | 117, 1 175 s | 117, 1 339 s | 0 | 117, 1 147 s |

## 7. Lo que no se hizo

- **Nada se cargó en la base.** Eso es F4: el cambio de esquema y la reconstrucción, que necesitan tu aprobación de las tres huellas.
- **La prueba siguió cerrada.** Solo se leyeron las etiquetas de los 9 escenarios del archivo y las de entrenamiento, para el costo inicial.

## 8. Siguiente: F4, si la apruebas

F4 hace el cambio de esquema de la opción A:
1. el tipo de experimento: desarrollo o final;
2. los indicadores con la numeración de la TB2;
3. una etapa de semillas y corridas para la comparación de desarrollo, que también resuelve E3 de DEV16;
4. la alternativa `xgboost`.

Después viene la reconstrucción, con tu aprobación de las tres huellas, y luego la carga y la conciliación.

**Evidencia:** `datos/evidencia/dev20-f3/`. Están los planes, la ejecución completa, la repetición y el informe. La bitácora está en `datos/evidencia/comparaciones/DEV20-DESARROLLO-01/`.

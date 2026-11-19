Escrito para: el Product Owner (qué se eligió y qué significa) y el equipo técnico (con qué se sigue en F5).

# DEV16 F4: simulación de validación y selección del modelo

- **Fecha:** 2026-11-19
- **Orden del PO:** «ejecútalo» (2026-11-19), después del informe de F3. Incluye la carga en la base que el PO aprobó para F4.
- **Modelo:** Opus, como pedía F0.
- **Rama:** `punto_de_retorno`. Sin push.

## 1. Resultado

**Gana la mediana**, en el criterio 5 (costo): empata con XGBoost en todo lo anterior.

| Criterio (D17) | Mediana | XGBoost | Margen para ganar | Resuelve |
|---|---|---|---|---|
| 1. Factibilidad tras la corrección | 8 de 8 (100 %) | 8 de 8 (100 %) | 100 % | Siguen los dos |
| 2. Cobertura | 8 de 8 (100 %) | 8 de 8 (100 %) | 100 % | Siguen los dos |
| 3. Demora media en SUMO, pareada (s/veh) | 86,55 | 87,40 | más de 2 s | Empate (0,85 s) |
| 4. Error de los verdes frente a la etiqueta (s) | 8,44 | 9,34 | más de 1 s | Empate (0,91 s) |
| 5. Costo | más barata | | | **Gana la mediana** |

- La selección se repite: rearmarla desde la bitácora da la misma huella (`selection-4207f71bb29cce5a`).
- **Ganar no era requisito** (HU09, D25). El proceso hizo lo previsto: ante la duda, gana lo simple.

## 2. Qué se simuló

- Los 8 escenarios de validación con referencia, con las semillas de finalistas (2001 a 2013) y la regla `selection-1.2.0` de las etiquetas (D19). Una semilla con la cohorte incompleta cuenta con su cota inferior.
- Tres planes por escenario: el de la mediana, el de XGBoost y el plan actual, que no compite (D18).
- **312 simulaciones**, 4 a la vez, con bitácora reanudable (`datos/evidencia/dev16-f4/bitacora.jsonl`). Todas terminaron y todas cuentan: ninguna semilla quedó sin cifra.

**Propuestas, después de la corrección de DEV13:**

| Plan | Estado | Ciclo |
|---|---|---|
| Mediana | 8 aceptadas sin cambios | 202 s en todos |
| XGBoost | 8 corregidas: solo se redondearon al segundo; todas estaban dentro de los límites | de 173 a 229 s |
| Plan actual | 8 aceptadas | 206 s |

**Demora media por escenario (s/veh) y semillas con colapso (de 13):**

| Escenario | Mediana | XGBoost | Plan actual |
|---|---|---|---|
| P1 al 85 % | 84,9 (4) | **67,9** (0) | 139,3 (3) |
| P1 al 95 % | 80,9 (1) | **75,7** (1) | 133,9 (7) |
| P1 al 100 % | **88,1** (2) | 99,7 (3) | 123,0 (4) |
| P2 al 70 % | 67,0 (1) | **54,8** (0) | 72,9 (1) |
| P2 al 95 % | 162,6 (1) | **113,3** (1) | 187,4 (0) |
| P3 al 55 % | **49,1** (0) | 76,6 (3) | 49,7 (0) |
| P3 al 75 % | 85,7 (5) | 85,3 (3) | 73,6 (5) |
| P4 al 75 % | **73,8** (1) | 125,9 (7) | 78,1 (3) |
| **Media** | **86,55** | **87,40** | **107,26** |

- **Lectura:** XGBoost gana con claridad cuando Javier Prado está más cargado (P1 al 85 y 95 %, y P2), y pierde con claridad cuando la carga se mueve a Los Frutales (P4) o la demanda es baja (P3 al 55 %). En promedio se compensan.
- Con 23 ejemplos de entrenamiento aprendió los patrones más representados, pero no lo bastante para ganar en todos.
- Los colapsos (atascos que empiezan dentro del cruce) dependen mucho de la semilla: el mismo plan colapsa en unas semillas y no en otras.

## 3. Incertidumbre (D20, solo informa)

Diferencia media pareada de la demora, con un intervalo del 95 %. Se remuestrean las 8 familias de validación 2 000 veces, con semilla 16.

| Comparación | Diferencia | Intervalo del 95 % |
|---|---|---|
| XGBoost menos mediana | +0,85 s | de −18,3 a +21,6 s |
| XGBoost menos plan actual | −19,9 s | de −47,8 a +10,2 s |
| Mediana menos plan actual | **−20,7 s** | **de −36,3 a −4,7 s** |

- Entre la mediana y XGBoost, el intervalo es muy ancho y pasa por cero. Con 8 familias, no hay manera de distinguirlos.
- **La mediana demora unos 21 s menos por vehículo que el plan actual, y el intervalo no llega a cero.** Es el resultado más firme de F4. Aun así es **desarrollo con demanda sintética**: la pregunta de la tesis se responde en DEV26, con el protocolo congelado y la prueba final. Además, la distancia a la etiqueta favorece a la etiqueta (D19).

## 4. Carga en la base (aprobada por el PO para F4)

| Paso | Resultado |
|---|---|
| Respaldo previo | `datos/reportes/bd/dev16-f4-20261119/respaldos/sql-afadf606c1a2065b/20261119T140828Z.dump` (312 MB, con su ficha) |
| `bd metricas --protocolo CASO001_DEV16_DESARROLLO_V2` | 312 métricas publicadas. Las 3 corridas «sin medir» son las de DEV00, ya decididas |
| `bd cargar --sueltas` (1.ª vez) | **Interrumpida**: la fila de entorno de los entrenamientos no traía Python ni sistema operativo. Quedaron cargadas, enteras, las 312 corridas y el conjunto; nada a medias |
| Corrección | Commit `59fd8bb`: esas dos columnas quedan «no registrado en el entrenamiento», sin inventar un valor. La prueba de las unidades ahora exige valor en cada columna obligatoria, y sin la corrección falla |
| `bd cargar --sueltas` (2.ª vez) | `20261119T142315Z_54408a37`, completa: 3 unidades cargadas (los dos entrenamientos y la selección), 7 003 ya estaban, 0 pendientes y 0 rechazadas. Huella de contenido `bc8496632bdaf937ccd19c3cfec2b1b0d124241243497c4768ceffd33653ff86` |
| `bd conciliar` | ver sección 7 |

**Filas nuevas:**

| Tabla | Filas |
|---|---|
| `aprendizaje.conjuntos` | 1 |
| `aprendizaje.conjunto_etiquetas` | 31 (23 de entrenamiento y 8 de validación; la base rechaza una de prueba) |
| `aprendizaje.entrenamientos` | 2 |
| `aprendizaje.metricas_modelo` | 30 (error en entrenamiento; y en validación: error, factibilidad antes y después, cobertura, rechazos y fallos, con numerador y denominador) |
| `aprendizaje.modelos` | 2 (en borrador, hasta el paquete de DEV17) |
| `aprendizaje.errores_por_escenario` | 80 (2 modelos × 8 escenarios × 4 tramos y el ciclo, antes y después de corregir) |
| `aprendizaje.seleccion` | 1 (ganador, motivo, los 5 criterios con sus cifras y los intervalos) |
| `simulacion.corridas` | +312, como `diagnostic` (ver E3) |

## 5. Decisiones de ejecución

| # | Decisión | Motivo |
|---|---|---|
| E1 | La demora del criterio 3 se compara **pareada**: solo los pares (escenario y semilla) que los dos tienen. Una semilla sin cifra sale del par y se informa | D19 pide una comparación pareada. En esta corrida no hizo falta excluir ningún par: los 104 cuentan |
| E2 | El criterio 4 usa los verdes **después** de corregir, que es el plan que se aplica. El error antes de corregir también se guarda | En la base (`errores_por_escenario`) están los dos |
| E3 | Las 312 corridas entran como `diagnostic` | El esquema solo admite búsqueda, finalistas, final o diagnóstico. Una etapa propia («validación del modelo») exige cambiar el esquema y reconstruir la base con aprobación de huellas. **Queda propuesto al PO.** El registro de la selección nombra cada corrida |
| E4 | El plan de cada escenario se simula una sola vez por semilla, aunque dos candidatos coincidan | Ahorra simulaciones sin cambiar el resultado. Esta vez no coincidieron: hubo 24 planes |
| E5 | El intervalo usa el percentil por rango más cercano, sobre la media de cada familia (todas pesan lo mismo) | Así se repite siempre y no inventa valores entre las repeticiones |
| E6 | La carga lee el conjunto, los entrenamientos y la selección como tres clases nuevas del catálogo de `datos/` | La conciliación las ve sin más cambios (cobertura en los dos sentidos) |

## 6. Pruebas

- 25 pruebas nuevas:
  - **`test_qa19_seleccion.py` (19):** el orden de D17; los márgenes exactos; gana la mediana ante la duda; la mediana puede ganar (QA19, «no obliga a que gane XGBoost»); el plan actual nunca compite; cobertura y factibilidad incompletas dejan fuera; una semilla sin cifra sale del par; el intervalo; el registro completo y repetible; publicar, leer y detectar un cambio; **QA15:** alterar, romper o borrar una etiqueta de la prueba no cambia la selección.
  - **`test_bd_carga_aprendizaje.py` (6):** las tres unidades de carga contra el diseño de la base.
- 4 996 pruebas unitarias pasan (1 omitida, propia de otro sistema operativo).
- ruff y pyright, sin errores.

## 7. Conciliación

`bd conciliar` sobre la base completa, después de la carga de F4 (salida 0; registro en `datos/reportes/bd/dev16-f4-20261119/conciliar.log`):

- **La base coincide con los archivos:** 139 274 archivos y 6 948 corridas, todas recalculadas (0 sin verificar). **0 diferencias.** En F1 eran 6 636 corridas: suben exactamente las 312 de la validación.
- **Cobertura de lo publicado (7 009):** 7 006 cargadas y 3 excluidas con decisión previa. 0 pendientes, 0 faltan y 0 sobran. El conjunto, los dos entrenamientos y la selección de DEV16 están entre las cargadas.
- **Aviso conocido, sin cambio:** 130 manifiestos de métricas 1.0.0 no registran la huella del protocolo. Son de DEV31 y ya aparecían, los mismos 130, en la conciliación de F1.

## 8. Lo que queda

1. **F5:** seguridad, ensayos de daño, inspección contra la documentación y el caso real, y el acta de cierre de DEV16 con la lista de aceptación de D25. Ver `docs/actas/2026-11-19-dev16-f5-cierre.md`.
2. **Propuesta E3:** una etapa propia para las corridas de validación del modelo (cambio del esquema y reconstrucción). Espera la decisión del PO.
3. **El entorno de los entrenamientos** no guarda Python ni el sistema operativo. Conviene agregarlos en DEV17, cuando se empaquete el modelo.
4. **`aprendizaje.curva_aprendizaje` sigue vacía:** F3 no registra el error por vuelta de entrenamiento. Su fuente sigue «pendiente DEV16» en el diccionario, y se puede llenar en DEV17 o en DEV25.

**Diccionario:** la fuente de las 7 tablas que ahora se cargan pasó de «pendiente DEV16» a «existe desde DEV16 F4» (`docs/bd/esquema.toml` y `docs/bd/diccionario.md`, regenerado). Es un texto del diccionario: el SQL no cambia, así que la huella del esquema sigue siendo `sql-afadf606c1a2065b`.

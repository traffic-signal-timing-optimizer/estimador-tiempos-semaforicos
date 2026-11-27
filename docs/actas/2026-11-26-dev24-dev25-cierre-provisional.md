Escrito para: el Product Owner, que pidió cerrar DEV24 y DEV25, y el equipo técnico. Dice qué quedó hecho, qué se comprobó y qué falta para el cierre definitivo.

# Acta 2026-11-26: cierre provisional de DEV24 y DEV25

- **Orden del PO (2026-11-26):** «cierra dev24 y dev25 y borra las bases vacías».
- **Rama:** `punto_de_retorno`. Sin push.
- **Es un cierre provisional.** El documento 02 pide para el cierre definitivo cosas que todavía no existen (sección 5). Lo que se cierra es la versión con los autos sin calibrar, que deja el modelo funcionando con datos sintéticos.

## 1. Qué quedó hecho

| Tarea | Resultado | Acta |
|---|---|---|
| DEV24: conjunto principal provisional | 112 escenarios (56 familias), partición 68 / 22 / 22 por familia, 112 búsquedas (18 144 simulaciones), 109 con referencia | `2026-11-23-dev24-f0-plan-provisional.md` |
| DEV25: selección provisional del estimador | Mediana y XGBoost entrenados con 68 escenarios y elegidos con 21 de validación en SUMO (819 simulaciones). **Gana la mediana: 59,9 s/veh contra 70,0 de XGBoost y 88,1 del plan actual** | `2026-11-24-dev25-f0-plan-provisional.md` |
| Carga única en la base | Etapas 1 a 3 terminadas; la base vigente tiene DEV24 y DEV25 | sección 3 |
| Clave de escenario (D12) | Nombre más huella del contenido; esquema 1.4.0-candidato | `2026-11-26-dev31-d12-clave-de-escenario.md` |

## 2. Inspección contra la documentación (documento 02 y 03)

| Criterio | Qué pide | Cómo quedó |
|---|---|---|
| QA14 | Una familia en una sola parte; sin fugas ni duplicados | Pruebas pasan. En los datos: 34 / 11 / 11 familias, ninguna repartida (revisión previa de DEV25) |
| QA16 | Búsqueda repetible; presupuesto respetado; sin candidato da `no_reference` | Pruebas pasan. En los datos: B = 40 + plan actual; los 3 escenarios sin finalista elegible quedaron `no_reference` |
| QA18 | Semillas de búsqueda, finalistas y final sin solaparse | Pruebas pasan. En el protocolo de DEV24: búsqueda 1001–1003, finalistas 2001–2013 (las mismas que usa la selección de DEV25) y final 3001–3013, sin solaparse |
| QA19 | Mediana y candidatos solo con desarrollo; no obliga a que gane XGBoost | Pruebas pasan. Ganó la mediana y la prueba no se leyó |
| QA20 | Un paquete alterado se bloquea | Pruebas pasan. Los dos paquetes de DEV25 dan `model verify` válido |
| QA21 | Una consulta válida no llama a SUMO | Pruebas pasan |
| QA22 | Corrección determinista y acotada | Pruebas pasan. Factibilidad final 21 de 21 en los dos modelos |
| «Registrar exclusiones y costo» (DEV24) | Exclusiones y simulaciones anotadas | 3 sin referencia con su motivo; costo en las actas de DEV24 y DEV25 |

- **Pruebas corridas al cerrar:** las de QA14, QA16, QA18 a QA22 y las 7 nuevas de la clave de escenario. Registro: `datos/reportes/bd/dev24-25-20261125/cierre_pruebas_qa.log` (resultado en la sección 6).
- **Pruebas de la base:** `pytest -m bd`, 163 de 163, antes del cambio (`p6_pytest_bd.log`).

## 3. La base de datos

| Etapa | Qué hizo | Resultado |
|---|---|---|
| 1. Métricas (2026-11-25) | 18 963 métricas nuevas | Terminó bien |
| 2. Preparar (00:09 a 19:28) | Carga de 26 625 unidades, conciliación con los archivos, regeneración desde cero y respaldo restaurado | Todo bien, `salida=0` |
| 3. Cambiar (20:40 a 21:07) | Pruebas de seguridad, cambio de nombre y comprobación final | Todo bien, `salida=0` |

- **Huellas aprobadas por el PO:**
  - esquema `sql-70f0f6b0cee26d0e`;
  - contenido `3acf472ac47f17ecd1a9ec03e9ddb0f5ce5ec40498ca09ed2da63d0d8edb8ad3`;
  - reglas `a84e8b8570c5dc407e8602a8e3e18688a64178d057e6cdd08f0df9e33bd00b7b`. Cambia respecto de la anterior **solo** en la función que dice la versión del esquema; disparadores, cegado, permisos, restricciones e índices son idénticos.
- **Escrito en** `docs/bd/huellas.json` (commit `89a4c30`).
- **Base anterior:** `semaforo_anterior_20261127014017`, guardada, no se borra.
- **Respaldo:** `datos/reportes/bd/dev24-25-20261125/respaldos/sql-70f0f6b0cee26d0e/20261126T235701Z.dump` (1,07 GB), restaurado y comparado.
- **No se repitió la conciliación después del cambio,** por decisión del PO. El documento 03 pide comprobar con conciliación después de cada carga, y esa conciliación se hizo en la etapa 2 sobre esta misma base; el cambio solo la renombra.

**Lo que tiene la base vigente** (visto con el usuario de lectura, que no ve la prueba):

| Qué | Cantidad |
|---|---|
| Corridas | 26 395 |
| Vehículos | 33,1 millones |
| Archivos | 528 832 |
| Búsquedas de DEV24 visibles | 90: 89 con referencia y 1 sin ella. Las 22 de prueba quedan ocultas |
| Particiones | 2 (DEV16 y DEV24) |
| Conjuntos de entrenamiento | 2 |
| Entrenamientos | 4 |
| Selecciones | 2. La de DEV25 elige `model-median-98e72cebe1adbf12` |
| Modelos y paquetes | 10, todos en borrador |
| Conflictos pendientes | 0. Las 3 exclusiones son las corridas de DEV00, ya decididas por el PO |
| Archivos de alcance desconocido | 1, oculto por la regla del cegado. En la base anterior eran 173 |

- **Bases vacías borradas** con OK del PO: `semaforo_pruebas_25444_aa15822a` y `semaforo_pruebas_28772_b2018da4` (0 filas, 11 MB cada una).

## 4. Inspección contra el caso real

El plan de la mediana que ganó (t1 = 88, t3 = 34, t5 = 30, t7 = 10 s; ciclo 186 s) cumple todos los límites del caso:

| Qué | Valor | Límite del caso |
|---|---|---|
| t1 (Javier Prado) | 88 | 30 a 110 |
| t3 (flecha de Javier Prado) | 34 | 15 a 60 |
| t5 (Los Frutales) | 30 | 25 a 70 |
| t7 | 10 | 5 a 30 |
| Ciclo | 186 | 120 a 240 |
| Javier Prado oeste→este recto (t1 + t2 + t3) | 127 | 50 a 175 |
| Los Frutales norte (t5 + t6 + t7) | 45 | 35 a 105 |

- Los ámbares y el todo rojo quedan fijos, como pide el caso.
- El verde más largo es el de Javier Prado, la vía con más flujo.
- **Pero el caso sigue sin calibrar:** su red está como `unverified` y los límites son la propuesta del equipo, pendiente de confirmar. Por eso los resultados son de desarrollo, no de la tesis final.

## 5. Lo que falta para el cierre definitivo

| Falta | Por qué | Depende de |
|---|---|---|
| Calibrar SUMO con los videos (DEV23 F4) | DEV24 depende de DEV23 | Que se procesen los videos |
| Congelar el protocolo del experimento principal | DEV24 pide «congelar dominio/protocolo» (DEC07) | El investigador y el asesor |
| Repetir DEV24 y DEV25 con los autos calibrados | Los resultados actuales son con valores sin calibrar | Lo anterior |
| Congelar el paquete ganador | DEV25 pide «congelar bundle»; `model freeze` exige el protocolo congelado | Lo anterior |
| Decidir qué hacer con H1 | La etiqueta tiene mucho ruido: XGBoost no supera a la mediana | El PO |
| Decidir si la demostración usa los modelos nuevos y si se activa un modelo | Hoy no hay modelo activo | El PO |
| Revisar si las próximas cargas pueden ser más ligeras | Guardar cada vehículo de cada búsqueda hace lenta la carga (33 millones de filas) | El PO; cambia el diseño de la base |

## 6. Resultado de las pruebas de cierre

- **1 246 pruebas pasan, ninguna falla** (2 min 54 s, `salida=0`). Son las de QA14, QA16, QA18, QA19, QA20, QA21 y QA22 más las 7 de la clave de escenario.
- Registro: `datos/reportes/bd/dev24-25-20261125/cierre_pruebas_qa.log`.
- **No se corrió la batería completa** del proyecto (más de 6 000 pruebas): solo las de los criterios de DEV24 y DEV25 y las de la base (`pytest -m bd`, 163 de 163).

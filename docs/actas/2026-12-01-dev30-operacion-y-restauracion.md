Escrito para: el Product Owner (si la entrega se puede operar y recuperar, y qué le toca aceptar) y el equipo técnico (respaldo, restauración y QA31).

# Acta 2026-12-01: DEV30 · operación, respaldo y restauración (QA31)

- **Orden del PO:** «continua» (2026-12-01), después de DEV27, con el visto bueno general para pasar de un paso a otro.
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Rama:** `punto_de_retorno`. Sin push.
- **Commits:**
  - `b376c22`: scripts de respaldo y restauración;
  - `96453c1`: la restauración admite el comprobante de `bd probar-respaldo`;
  - el commit de esta acta, que incluye el manual y las huellas de la base.
- **Horas:** las pruebas corrieron entre el 2026-12-01 23:47 y el 2026-12-02 00:49 UTC (tarde y noche del 2026-12-01 en Lima).
- **Qué pide DEV30** (documento 02):
  - manual probado;
  - respaldo;
  - modelo activo que cambia de una sola vez y vuelta atrás compatible;
  - acta de aceptación funcional.

  Lo verifica QA31: un lote cancelado y el respaldo de la versión aceptada; reiniciar, restaurar, cambiar de modelo y volver atrás.

## 1. En pocas palabras

- **La versión aceptada tiene un respaldo completo y verificable,** en `D:\respaldos\semaforo\version-aceptada-20261201`:
  - código, caso, modelos, protocolos, etiquetas, hitos, la entrega ENT4, 22 corridas completas y la base;
  - 45 686 archivos y 1,8 GB, cada uno con su huella.
- **Se restauró en una carpeta limpia y quedó equivalente a la original:**
  - 66 de 66 consultas con el mismo plan;
  - 22 de 22 simulaciones idénticas;
  - la base restaurada con la misma huella.
- **QA31 pasa:**
  - una simulación cortada a la fuerza nunca queda como buena;
  - el modelo activo se cambia y se devuelve, y las consultas lo siguen.
- **Hay un manual nuevo:** [operacion-y-restauracion.md](../manuales/operacion-y-restauracion.md), con los comandos probados.
- **Se corrigió una omisión mía de DEV26.** No había actualizado la referencia de la base después de cargar la prueba final, y `bd verificar` daba código 5 aunque nada estaba alterado (sección 6).
- **Le toca al PO:**
  - dar o no la **aceptación funcional** (sección 8);
  - decidir si se **activa el modelo** en `datos` (sección 7).

## 2. Decisiones de ejecución

| # | Decisión | Por qué |
|---|---|---|
| D1 | El respaldo lleva lo esencial: código (`git bundle`), caso, escenarios, todo `derivados` menos las entradas, métricas y réplicas de las corridas, la entrega ENT4, 22 corridas completas de muestra y el `.dump` de la base | `datos` pesa unos 130 GB. Las 26 mil corridas de desarrollo (unos 110 GB) se regeneran simulando. El documento 03 pide «código, lock, casos, manifiestos, derivados autorizados, particiones, modelos y protocolos» |
| D2 | Sin videos ni `originales/` | Se respaldan aparte, con su autorización (Ley 29733; documento 03) |
| D3 | Restaurar en `D:\tmp\dev30-limpia` con el Python del sistema, y crear el entorno con `uv sync --frozen` | Es una carpeta limpia, sin nada del proyecto original |
| D4 | Muestra para `reproduce`: las 22 corridas del modelo con la semilla 3001, una por escenario de prueba | Cubre todos los escenarios en pocos minutos. Las 1 027 ya se repitieron en DEV27 |
| D5 | La prueba de cambio de modelo se hizo en la copia restaurada, no en `datos` | Activar un modelo en `datos` cambia lo que responde la consulta por defecto, y eso lo decide el PO (sección 7) |

## 3. Respaldo

| Paso | Comando | Resultado |
|---|---|---|
| Base | `bd respaldar --carpeta D:\respaldos\semaforo` | `sql-edaa4c0d67434777/20261201T234711Z.dump`, de 845 MB, con huella `347e86bb…` y ficha |
| Versión | `scripts/dev30_respaldo.py`, con el código de `b376c22` | 45 686 archivos y 1,8 GB en 7 minutos. `respaldo.json` con huella `531af8f0…` |

- **Registros:** `datos/evidencia/dev30/bd_respaldar.log` y `respaldo.log`.
- **El código del respaldo es el de `b376c22`.** No incluye la corrección `96453c1`, ni este manual ni esta acta. El próximo respaldo los llevará. El script que hay que usar para restaurar es el del commit vigente (sección 4).

## 4. Restauración en carpeta limpia y equivalencia

Registros: `datos/evidencia/dev30/dev30-restaurar.log` y `dev30-comprobaciones.log`.

| Paso | Resultado |
|---|---|
| `dev30_restaurar.py` | Respaldo íntegro (45 686 archivos). El clon quedó en `b376c22`, y 45 682 archivos se copiaron con su huella, en 5 minutos |
| `uv sync --frozen` | Entorno creado en 14 s, con las versiones de `uv.lock`. Esta laptop tiene uv 0.13.6, y el manual de instalación dice 0.13.2: no hubo diferencia |
| `git status` | Limpio, en `b376c22` |
| `doctor` | «Diagnóstico todo bien» (SUMO 1.27.1 y disco) |
| `export verify` de la entrega ENT4 | Íntegra: 10 495 y 11 archivos |
| `dev27_replica.py consultas` | **66 de 66 iguales** |
| `reproduce` de las 22 corridas de muestra | **22 de 22 equivalentes** |
| `bd probar-respaldo`, con el `.dump` del respaldo | «archivo coincide, restauración exitosa, contenido coincide». La huella `adcf4794…` es igual a la de la ficha |

**Respaldo alterado** (sobre una copia, borrada al terminar):

| Prueba | Resultado |
|---|---|
| Un archivo cambiado | «No se restaura: cambió un archivo: datos/casos/caso-001/case.json» |
| Un archivo de más | «No se restaura: sobra un archivo» |
| Un archivo de menos | «No se restaura: falta un archivo» |
| Destino que ya existe | «No se restaura: el destino ya existe» |

En ningún caso se creó la carpeta de destino.

**Hallazgo en la revisión y su corrección (`96453c1`):**

- **Qué pasó:** `bd probar-respaldo` deja un comprobante (`.verificacion-<fecha>.json`) junto al `.dump`. Al probar el `.dump` que está dentro del respaldo, ese comprobante quedó como un archivo de más, y la restauración lo habría rechazado.
- **Qué se cambió:** la restauración acepta **solo** esos comprobantes dentro de `base/`, y avisa que los vio. Cualquier otro archivo de más se sigue rechazando. Se comprobó con un respaldo de prueba y con el respaldo real, que se volvió a restaurar en otra carpeta limpia (después borrada).

## 5. QA31: lote cancelado, reinicio y modelo

Todo se hizo en la copia restaurada.

| Prueba | Resultado |
|---|---|
| Lanzar `simulate run` y cortarlo a la fuerza a los 4 s (`taskkill /F /T`) | Quedó a medias `.tmp-f121lv9m`, con el bloqueo de `20261202T000607Z_simulation_113665d6` |
| Reiniciar: otra `simulate run` | Terminó bien y apartó la cortada: «Corridas caídas apartadas: .incompletas/20261202T000607Z_simulation_113665d6», con `INCOMPLETA.json`. No se borró nada |
| Buscar la corrida cortada | «la ejecución no existe»: **nunca cuenta como `succeeded`** |
| Corrida que pasa el tiempo máximo (`--wall-timeout 1`) | `failed`, `SIM_TIMEOUT`, salida 4 |
| Modelo activo, al empezar | «No hay modelo activo para este caso» |
| Activar el clasificador de DEV26 y consultar sin `--model` | Usa el activo y da un ciclo de 121 s, igual que en la prueba final |
| Activar la mediana y consultar | Usa la mediana: ciclo de 193 s |
| Volver atrás y consultar | Vuelve al clasificador: ciclo de 121 s |
| Historial | Una línea por cada cambio (activar, activar, volver atrás) |
| Vuelta atrás incompatible (si cambió el caso) | `tests/unit/test_dev21_modelo_activo.py`: 11 de 11 pasan en la copia restaurada |

**Primer intento fallido de las consultas.** Las tres consultas de la primera pasada fallaron antes de consultar, porque Python en Windows no entiende la ruta `/d/tmp`. Activar, cambiar y volver atrás sí se hicieron, así que el historial tiene 5 líneas en lugar de 3. La secuencia se repitió con `D:/tmp`. El registro lo dice.

## 6. Referencia de la base (omisión de DEV26)

- **Qué pasó:** `bd verificar` en la base vigente dio **código 5**, «base con cambios». Los archivos estaban bien: 42 076 archivos raíz revisados, 0 cambiaron. Las 2 149 diferencias con la referencia eran filas nuevas:
  - 4 hitos;
  - 66 consultas con sus reglas y tramos;
  - 1 716 filas de comparación y 15 de costos;
  - 2 entornos;
  - las corridas de la prueba final.

  Todo eso es lo que cargó DEV26.
- **Por qué:** la referencia guardada en git (`docs/bd/huellas.json`, commit `287f097`) era de antes de esa carga. **Después de `bd cargar` faltó actualizarla.** Es una omisión mía en DEV26.
- **Qué se hizo:** `bd verificar --huellas docs/bd/huellas.json`, como después de las cargas anteriores (`6cae727` y `da08bb9`), y la referencia queda en el commit de esta acta. La nueva huella de contenido, `adcf4794…`, es la misma que registra la ficha del respaldo de la base.
- **El manual** ahora dice que hay que hacerlo después de cada carga.
- **Registros:** `datos/evidencia/dev30/bd_verificar.log` y `bd_huellas.log`.

## 7. Decisión pendiente: activar el modelo en `datos`

Hoy, en `datos`, **no hay modelo activo**: la consulta por defecto usa la mediana más reciente.

| Opción | Qué pasa |
|---|---|
| A. Activar el clasificador de DEV26 (`20261129T182158Z_20b1473b`) | La consulta por defecto usa el modelo que ganó la prueba final. Sigue figurando como «borrador», porque solo está congelado por el hito de la prueba. Se puede volver atrás con `model rollback`, pero el anterior sería «ninguno», así que para deshacerlo habría que activar la mediana |
| B. Dejarlo sin activar hasta tener datos reales | Nada cambia. El modelo es sintético y sin calibrar |

**Mi recomendación era la B.** El modelo solo vale para datos sintéticos, y la consulta por defecto no debería dar a entender que está listo para el cruce real. El mecanismo ya quedó probado en la copia restaurada.

**Decisión del PO (2026-12-01, hora de Lima): opción A,** para demostrar al asesor el sistema funcionando con datos sintéticos.

- Activado el 2026-12-02 03:35 UTC: `bundle-xgboost-plan-86fa58fd9fc8687a`, sigue como borrador; anterior: ninguno.
- **Consulta de prueba** `DEV30-activacion-prueba-1`, sin `--model`: aceptada con el modelo activo, ciclo de 121 s. Avisó `FUERA_DE_LO_APRENDIDO` en 3 entradas, como corresponde a esa solicitud. Carpeta `datos/derivados/consultas/caso-001/20261202T033545Z_3b38e901`.
- **Para deshacerlo:** `model activate` con la mediana `20261129T030800Z_8d2f2caa`, que deja la consulta como antes.
- **Validez:** solo para datos sintéticos. Antes de usarlo con datos reales hay que calibrar y congelar.

## 8. Aceptación funcional (la da el PO)

| Criterio (DEV30, QA31, documento 03) | Estado |
|---|---|
| Manual probado | Hecho: [operacion-y-restauracion.md](../manuales/operacion-y-restauracion.md), secciones 2 a 5 probadas, salvo 5.4, que lo dice |
| Respaldo de la versión aceptada, con huellas y fecha | Hecho |
| Restauración en carpeta limpia, reproducible | Hecho: equivalencia de consultas, corridas y base |
| Corrida incompleta nunca `succeeded` | Hecho |
| Modelo activo que cambia de una sola vez, con vuelta atrás compatible | Hecho en la copia. La vuelta atrás incompatible está cubierta por las pruebas |
| Acta de aceptación funcional | **Dada por el PO el 2026-12-01** (hora de Lima): «doy aprobación al cierre de DEV30» |

**DEV30 queda cerrada.**

## 9. Lo que queda

- **Decisiones del PO, ya tomadas:** la conformidad (sección 8) y el modelo activo, opción A (sección 7).
- **Sin probar:** restaurar la base real desde el `.dump` con `pg_restore`, que no se hizo para no tocar la base vigente. La base se puede regenerar desde los archivos, y el respaldo se probó en una base temporal.
- **Para que el respaldo sobreviva a la laptop:** hay que guardar una copia fuera de ella (manual, sección 4).
- **Carpetas en `D:\tmp`:**
  - `D:\tmp\dev30-limpia`, la copia restaurada de unos 2 GB: **borrada con el OK del PO** al cerrar DEV30. El respaldo de `D:\respaldos\semaforo` no se tocó;
  - `D:\tmp\dev30-solicitudes` tiene las tres solicitudes de prueba.
- **Validez:** todo vale para datos sintéticos.

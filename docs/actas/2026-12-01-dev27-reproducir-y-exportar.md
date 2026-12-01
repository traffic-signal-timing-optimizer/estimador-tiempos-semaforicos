Escrito para: el Product Owner (qué se repitió, qué se entrega y qué falta) y el equipo técnico (cómo se repite y se verifica).

# Acta 2026-12-01: DEV27 · reproducir y exportar la evidencia de la prueba final

- **Orden del PO:** «sigue con DEV27» (2026-12-01), con el visto bueno general para pasar de un paso a otro.
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Rama:** `punto_de_retorno`. Sin push.
- **Commits:**
  - `fae555c`: script de réplica;
  - `d9bf9bf`: script de la entrega y `/entregas/` fuera de git.
- **Qué pide DEV27** (documento 02): verificar huellas y ejecutar la réplica, exportar la lista permitida sin videos y generar el manifiesto de entrega. Resultado esperado: ENT4 con I9, verificado con QA29 y QA31.

## 1. En pocas palabras

- **Se repitió toda la prueba final y dio exactamente lo mismo.**
  - Las 66 consultas devolvieron el mismo plan y el mismo estado.
  - Las 1 027 simulaciones salieron idénticas a las originales, con las mismas entradas y las mismas salidas completas de SUMO.
  - **I9 = 100 %**, que es la meta de la tesis.
- **La evidencia de la prueba final quedó empaquetada** en `entregas/ENT4-DEV26-sintetico/`:
  - 10 523 archivos y 780 MB;
  - con la huella de cada archivo;
  - sin videos, sin originales y sin las salidas completas de SUMO.
- **Las protecciones funcionan sobre el paquete real (QA29).** Un archivo alterado o un video agregado se detectan, y no se puede sobrescribir ni exportar dentro de `datos`.

## 2. Decisiones de ejecución

Ninguna salió de lo planificado, así que no se pidió una aprobación aparte.

| # | Decisión | Por qué |
|---|---|---|
| D1 | Repetir **todas** las corridas (1 027), no una muestra | Cada una tarda unos 7 a 12 s, así que todas caben en menos de una hora con 4 a la vez. Es la evidencia más fuerte para I9 |
| D2 | Repetir también las 66 consultas (modelo, mediana y XGBoost), en memoria y sin publicar | La prueba depende de los planes que dio el modelo, no solo de las simulaciones |
| D3 | Tolerancia: la de DEV08 (1e-9 relativa y absoluta), sin comparar horas ni registros de SUMO | Es la «tolerancia documentada» de I9. En la práctica, todo salió idéntico |
| D4 | Entrega en una carpeta nueva `entregas/`, fuera de `datos` y de git | La exportación no admite destinos dentro de `datos`, y 780 MB no van al repositorio |
| D5 | La entrega lleva tres partes y un índice (sección 4) | La exportación de DEV21 cubre la comparación, pero no los hitos, el protocolo, la partición, la página de resultados ni las actas |

## 3. Réplica (I9, QA09)

| Qué | Cómo | Resultado |
|---|---|---|
| Consultas | `scripts/dev27_replica.py consultas`: la misma solicitud con el mismo paquete. Compara estado, plan, duraciones propuestas y errores | **66 de 66 iguales**: 22 del modelo y 22 de la mediana aceptadas; 22 de XGBoost corregidas, también iguales |
| Corridas | `scripts/dev27_replica.py corridas --workers 4`, que usa `reproduce_run` de DEV21 | **1 027 de 1 027 equivalentes**, con entradas iguales en todas y ningún motivo de diferencia |

- **Duración de las corridas:** de 21:54 a 22:45 UTC, 51,5 minutos, con 12,0 s por corrida en promedio.
- **Qué compara cada réplica:** los viajes (`tripinfo.xml`), las estadísticas, las trayectorias (`fcd.xml.gz`), el resumen, la cohorte conciliada y la conciliación. Quedan fuera solo los registros de texto de SUMO y los tiempos de ejecución, como manda QA09.
- **I9 = (réplicas equivalentes / réplicas hechas) × 100 = 1 093 / 1 093 = 100 %.**
- **Dónde está la evidencia:** en `datos/evidencia/dev27/`:
  - `replica_consultas.jsonl` y `replica_corridas.jsonl`, una línea por objeto;
  - `replica_corridas.log`;
  - `resumen_replica.txt`.
- **Lo que queda en `datos`:**
  - Cada corrida repetida quedó publicada en `datos/ejecuciones/`, con su reporte en `datos/derivados/replicas/`. Las originales no se tocaron.
  - Estas 1 027 corridas nuevas **no se cargaron en la base**. Si en el futuro se corre `bd cargar`, aparecerán como unidades nuevas. Hay que decidir si se cargan o si se dejan fuera del alcance (sección 7).

## 4. Paquete de entrega ENT4

`scripts/dev27_entrega.py --destination entregas/ENT4-DEV26-sintetico`, con el código del commit `d9bf9bf`. Registro en `datos/evidencia/dev27/entrega.log`.

**Antes de copiar, el script verifica:**

- la comparación y cada hito, con sus lectores oficiales;
- que el hito de apertura sea de este experimento;
- que cada acta de hito esté en su commit;
- que las actas y los scripts entregados no tengan cambios sin confirmar.

| Parte | Qué lleva | Archivos |
|---|---|---|
| `comparacion/` | `export comparison` de DEV21: la comparación, sus 66 consultas con sus paquetes, el resumen de cada una de las 1 027 corridas (entradas y métricas) y el caso, con `exportacion.json` | 10 495 |
| `congelamientos/` | Los 4 hitos (protocolo, partición, modelo y apertura), el archivo del protocolo `dev24-m1.json` y la partición `da718bd47f338f99`, con la misma lista permitida | 11 |
| `documentos/` | Página de resultados y su manifiesto, salida de `dev26_indicadores.py`, bitácoras y resumen de la réplica, las 5 actas de DEV26 y los 3 scripts, copiados del commit vigente | 14 |
| `entrega.json` | Índice: commit, entorno, experimento, huella de la comparación, cada hito con su acta y commit, la huella de cada `exportacion.json` y de cada documento, la réplica (I9) y lo que quedó fuera | 1 |

- **Total:** 10 523 archivos, 780 MB.
- **Huella de `entrega.json`:** `eef4654a1eeb3f4958df4b4451a6d5e5902ebd4d8bcf0bdb34babbc9be52dc17`.
- **Después de copiar:**
  - `export verify` da «íntegro» en los dos paquetes;
  - hay 0 videos;
  - cada documento conserva su huella.
- **Quedó fuera a propósito**, y `exportacion.json` lo dice: las salidas completas de SUMO de las 1 027 corridas, según la decisión D3 de DEV21. Con las entradas exportadas, cada corrida se puede volver a simular.

## 5. Seguridad (QA29)

Se hizo sobre una copia de ensayo del paquete en `d:/tmp`, borrada al terminar. Registro en `datos/evidencia/dev27/qa29.log`.

| Prueba | Esperado | Resultado |
|---|---|---|
| Paquete sin tocar | Íntegro | Íntegro, 11 archivos |
| Archivo alterado | Bloquea | Los archivos exportados quedan de **solo lectura**, así que el primer intento de alterarlo falló. Sin ese atributo y con el archivo alterado, la verificación dio `HASH_MISMATCH: un archivo fue modificado` |
| Video agregado (`clip.MP4`) | Rechazado | `HASH_MISMATCH`: sobra un archivo |
| Exportar al mismo destino | No sobrescribe | `RUN_EXISTS` |
| Exportar dentro de `datos` | Rechazado | `PATH_NOT_ALLOWED`, y no se creó nada |
| Pruebas automáticas `tests/security/test_dev21_export.py` | Pasan | 35 de 35 |

## 6. Revisión contra la documentación

| Criterio (HU14, DEV27, QA09, QA29, QA31) | Estado |
|---|---|
| Identificadores, huellas, versiones y semillas | Cumplido: en cada manifiesto y en `entrega.json` |
| Sin sobrescritura | Cumplido (QA29) |
| Videos excluidos | Cumplido: la lista permitida, la verificación y el conteo dan 0 |
| Repetición dentro de tolerancia (I9) | Cumplido: 100 % |
| Modelos, consultas y evaluación incluidos | Cumplido: en `comparacion/` y `congelamientos/` |
| QA09: las horas no se comparan | Cumplido: se excluyen de la réplica |
| QA31: restaurar, cambiar de modelo y volver atrás | **No es de esta tarea.** La restauración del respaldo y el cambio de modelo se prueban en DEV30, que depende de DEV27 |

## 7. Lo que queda

- **QA31** se hace en DEV30.
- **Las 1 027 corridas repetidas** no se cargaron en la base. Antes del próximo `bd cargar` hay que decidir si se cargan o si se agregan al alcance como «fuera». Mientras tanto no molestan.
- **Disco:** la réplica sumó unos 1,6 GB en `datos`, y la entrega 780 MB en `entregas/`. Quedan más de 130 GB libres en cada disco.
- **Validez:** todo vale para datos sintéticos. Con datos reales se arma una entrega nueva con los mismos scripts.

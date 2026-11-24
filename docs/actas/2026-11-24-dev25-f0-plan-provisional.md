Escrito para: el Product Owner, que pidió ejecutar el plan sin esperar su visto bueno y lo revisará después, y el equipo técnico (qué se usa y con qué reglas).

# Acta 2026-11-24: DEV25 · F0 (plan de la selección provisional del estimador)

- **Orden del PO (2026-11-24):** «Ejecuta 1, 2 y 3. No esperes mi aprobación para 2. Ejecútalos en el orden que creas conveniente». Los puntos eran:
  1. la revisión rápida de los 112 escenarios de DEV24;
  2. este plan;
  3. entrenar y elegir.
- **Qué significa:** este plan **no tuvo el visto bueno previo del PO**. Por eso todas las decisiones son prudentes y reversibles:
  - nada se borra;
  - no se toca la base de datos;
  - no se congela nada;
  - no se cambia el modelo activo;
  - todo queda rotulado **provisional**.
- **Rama:** `punto_de_retorno`. Sin push.

## 1. Para qué sirve

DEV25 elige el estimador del caso con el conjunto principal (documento 02: «aplicar protocolo de selección con desarrollo; revisar cobertura, correcciones y desempeño; congelar bundle»).

**Aquí se hace provisional:**
- El conjunto de DEV24 se armó con los valores de los autos **sin calibrar**, porque DEV23 espera los videos.
- Por eso **no se congela el paquete:** `model freeze` exige el protocolo congelado, y ese protocolo es decisión del investigador y del asesor (DEC07).
- Cuando haya calibración, DEV24 y DEV25 se repiten con los mismos pasos.

**Lo que sí deja:**
- un modelo entrenado con **68 escenarios** en vez de 23;
- elegido en **21 escenarios de validación** en vez de 8;
- dos paquetes en borrador, que se pueden usar en la demostración al asesor.

## 2. Decisiones (por delegación del PO, todas revisables)

| # | Decisión | Por qué |
|---|---|---|
| D1 | **Las mismas reglas de DEV16 F0, sin cambios:**<br>- entradas y salidas (D11, D12);<br>- mediana (D13);<br>- las 12 configuraciones de XGBoost (D14), elegidas solo con entrenamiento en 4 bloques de familias (D15);<br>- semilla 16 (D16);<br>- orden de selección (D17): factibilidad, cobertura, demora simulada con más de 2 s de ventaja, precisión con más de 1 s, costo;<br>- 3 planes por escenario: mediana, XGBoost y plan actual (D18);<br>- semillas de finalistas 2001 a 2013 (D19);<br>- intervalos por remuestreo de familias, 2 000 veces (D20) | Las reglas se fijaron antes de ver resultados y no se ajustan ahora que hay más datos. Así, DEV16 y DEV25 se comparan con las mismas reglas |
| D2 | **Conjunto:** el de DEV24, es decir el conjunto `20261123T070153Z_da718bd4`, la partición `da718bd47f338f99` y las etiquetas de `CASO001_DEV24_PROVISIONAL`.<br>- Entrena con 68 escenarios de entrenamiento.<br>- Elige con 21 de validación; `P1-N085-V02-S01` queda excluido por no tener referencia.<br>- **La prueba no se lee**: sus 22 escenarios quedan para DEV26 | La división por familias de DEV24 evita que dos variantes parecidas queden una en entrenamiento y otra en validación |
| D3 | **Comandos del programa** (DEV17):<br>- `model train --algorithm median` y `--algorithm xgboost`;<br>- `model select`;<br>- `model package` y `model verify`.<br>Solo el armado del conjunto usa un guion, `scripts/dev25_conjunto.py`, porque no hay comando para ese paso | DEV17 ya demostró que los comandos dan lo mismo que los guiones de DEV16, byte a byte |
| D4 | **Configuración de la selección:** `configs/seleccion/dev25-provisional.json`.<br>- Regla `selection-1.2.0`, la misma de las etiquetas.<br>- Opciones de SUMO del caso: `lateral-resolution` 0,8 y `collision.check-junctions`.<br>- Bitácora en `datos/evidencia/dev25-provisional/bitacora.jsonl`, que se puede reanudar | Las opciones de SUMO deben ser las mismas con que se buscaron las etiquetas |
| D5 | **Dos paquetes en borrador**, de la mediana y de XGBoost.<br>- **No se congelan.**<br>- **No se activan:** no hay modelo activo y sigue sin haberlo. La demostración pide el modelo con `--model` | Activar un modelo provisional cambiaría lo que responde `plan estimate` por defecto. Eso lo decide el PO |
| D6 | **Recursos:**<br>- 4 simulaciones a la vez;<br>- ninguna nueva con menos de 2 GB de memoria libre;<br>- se detiene con menos de 50 GB de disco | Las reglas de DEV16 y DEV24 |
| D7 | **La base de datos no se toca.** El conjunto, los entrenamientos, la selección y los paquetes se cargan junto con DEV24, en una sola reconstrucción, cuando el PO lo indique | Lo acordado con el PO el 2026-11-24 |

## 3. Costo estimado

- **Entrenar:** unos minutos. Son 12 configuraciones por 4 bloques, sin SUMO.
- **Seleccionar:** 21 escenarios × 3 planes × 13 semillas = **819 simulaciones**, menos las repetidas si dos candidatos proponen el mismo plan. Con el ritmo de DEV24, **de 40 a 70 minutos**.
- **Disco:** unos 2 GB.

## 4. Revisión previa de DEV24 (punto 1): sin problemas

- **Guion y resultado:**
  - `datos/evidencia/dev24-provisional/revision_previa_dev25.py`;
  - `datos/evidencia/dev24-provisional/revision-previa-dev25.json`.
  Solo lee: no escribe nada fuera de su resultado. Tardó 16 minutos.
- **Qué comprobó:**
  - están los 112 escenarios y la partición tiene los mismos;
  - ninguna familia quedó repartida entre dos partes (34 / 11 / 11 familias);
  - cada escenario tiene su resumen, con la misma parte que la partición, 162 simulaciones, el protocolo y el menú de DEV24, y la evidencia correcta;
  - cada etiqueta es de su escenario, del protocolo de DEV24, y su estado coincide con su plan;
  - **la búsqueda de cada uno de los 112 se verificó contra su bitácora, sus entradas y sus corridas** (`verify_search_evidence`, sin volver a medir).
- **Resultado:** 0 problemas.
  - Entrenamiento: 68 escenarios con referencia.
  - Validación: 21 con referencia y 1 sin ella.
  - Prueba: 20 con referencia y 2 sin ella.
- **Código de las etiquetas:** 55 escenarios se hicieron con el commit `7a42a04` y 57 con `a7ad56e`, los dos sin cambios sin guardar. Entre esos commits solo cambiaron dos documentos (el acta y el manual de la demostración). El código que etiqueta es el mismo.

## 5. Conjunto y entrenamiento

- **Conjunto:** `derivados/conjuntos/caso-001/20261124T080407Z_4ad931d0` (`dataset-080ac0ffd999dc32`), con el guion `scripts/dev25_conjunto.py` (commit `030bd13`).
  - 68 filas de entrenamiento y 21 de validación.
  - 1 excluida: `P1-N085-V02-S01`, sin referencia.
  - Ninguna de prueba.
  - Entradas: 115 del vector y 4 del resumen. Salidas: t1, t3, t5 y t7.
- **Mediana** (`model train --algorithm median`): `model-median-98e72cebe1adbf12`, en `derivados/entrenamientos/caso-001/20261124T080420Z_fa0095e4`.
  - Verdes: t1 = 88, t3 = 34, t5 = 29,5 y t7 = 10 s.
  - En DEV16 eran otros, con un ciclo de 202 s.
  - Error medio en entrenamiento: 8,17 s.
- **XGBoost** (`model train --algorithm xgboost`): `training-800a58f790600835`, en `derivados/entrenamientos/caso-001/20261124T080430Z_b031d4f1`.
  - Error medio en entrenamiento: 5,88 s.
  - **Validación cruzada, solo con entrenamiento:**

| Configuración | Error medio de los 4 tramos (s) |
|---|---|
| Mejor de las 12 (`d2-n050-vector_summary`) | 8,34 |
| Elegida (`d2-n050-vector`, la más simple dentro de 0,5 s) | 8,38 |
| Peor de las 12 | 8,69 |
| **Mediana, en los mismos bloques** | **8,34** |

- **Hallazgo H1:** **XGBoost no predice la etiqueta mejor que la mediana**, ni siquiera con 68 escenarios.
  - Las 12 configuraciones quedan dentro de 0,35 s entre sí, y la mejor empata con la mediana.
  - **Lectura probable:** la etiqueta (el mejor de 41 planes sorteados) tiene mucho ruido. Muchos planes distintos quedan a menos de 2 s del mejor, así que cuál gana depende en buena parte de la suerte del sorteo y de las semillas, no solo de la demanda. Lo que importa es el desempeño en SUMO, que decide la sección 6.

## 6. Selección en SUMO: gana la mediana

- **Comando:** `model select` con `configs/seleccion/dev25-provisional.json` (commit `8fb2598`).
  - 63 propuestas, todas admisibles: 21 escenarios × 3 planes.
  - **819 simulaciones**, todas terminadas y todas cuentan. Tardaron 37 minutos (de 03:06 a 03:43).
- **Selección:** `selection-e62454548b2cfe4f`, en `derivados/selecciones/caso-001/20261124T084331Z_e806c744`.
- **Evidencia:** en `datos/evidencia/dev25-provisional/`:
  - `bitacora.jsonl`;
  - `seleccion.json` y `seleccion.log`;
  - `propuestas.json`;
  - el conjunto, los entrenamientos y los paquetes.

| Criterio (D17 de DEV16) | Mediana | XGBoost | Resuelve |
|---|---|---|---|
| 1. Factibilidad tras la corrección | 21 de 21 | 21 de 21 | Siguen los dos |
| 2. Cobertura | 21 de 21 | 21 de 21 | Siguen los dos |
| 3. Demora media en SUMO (s/veh) | **59,9** | 70,0 | **Gana la mediana por 10,1 s**, más que el margen de 2 s |

- **Plan actual,** que no compite: 88,1 s/veh.
- **Propuestas:**
  - **La mediana propone el mismo plan en los 21 escenarios:** t1 = 88, t3 = 34, t5 = 30 y t7 = 10, con un ciclo de 186 s. La corrección solo redondeó t5, de 29,5 a 30.
  - **XGBoost propone ciclos de 143 a 191 s.**

**Intervalos del 95 %** (D20: se remuestrean las 11 familias de validación 2 000 veces, con la semilla 16; solo informan):

| A − B | Diferencia media (s/veh) | Intervalo 95 % |
|---|---|---|
| XGBoost − mediana | +10,3 | −2,5 a +25,1 (cruza el cero) |
| Mediana − plan actual | **−28,0** | −47,1 a −10,1 |
| XGBoost − plan actual | **−17,7** | −27,6 a −11,5 |

**Demora media por escenario (s/veh) y semillas con colapso (de 13):**

| Escenario | Mediana | XGBoost | Plan actual |
|---|---|---|---|
| P1-N085-V01 | **62,8** (2) | 77,5 (4) | 87,7 (2) |
| P1-N095-V01 | 76,1 (2) | **74,6** (2) | 157,0 (5) |
| P1-N095-V02 | **62,8** (2) | 177,0 (5) | 129,6 (5) |
| P1-N100-V01 | **54,3** (0) | 129,1 (2) | 96,5 (1) |
| P1-N100-V02 | **71,3** (3) | 95,8 (5) | 161,9 (5) |
| P2-N050-V01 | 45,0 (0) | **40,6** (0) | 56,5 (1) |
| P2-N050-V02 | 40,8 (0) | **38,7** (0) | 53,4 (0) |
| P2-N070-V01 | 55,8 (1) | **53,5** (2) | 66,2 (0) |
| P2-N070-V02 | 47,5 (0) | **45,7** (0) | 69,5 (0) |
| P2-N095-V01 | **108,0** (1) | 122,8 (4) | 197,8 (2) |
| P2-N095-V02 | **105,5** (1) | 136,6 (4) | 190,1 (0) |
| P3-N045-V01 | 40,1 (0) | **34,4** (0) | 44,4 (0) |
| P3-N045-V02 | 37,4 (0) | **35,0** (0) | 48,4 (0) |
| P3-N055-V01 | **38,0** (0) | 49,5 (5) | 57,6 (3) |
| P3-N055-V02 | 71,7 (6) | **41,6** (2) | 56,8 (2) |
| P3-N075-V01 | **54,6** (4) | 59,0 (2) | **54,6** (1) |
| P3-N075-V02 | **43,7** (1) | 44,4 (1) | 66,2 (3) |
| P4-N040-V01 | 55,2 (1) | **43,6** (1) | 54,0 (1) |
| P4-N040-V02 | 41,9 (0) | **40,9** (0) | 47,5 (1) |
| P4-N075-V01 | 63,7 (2) | **46,9** (0) | 72,3 (1) |
| P4-N075-V02 | 82,3 (2) | 82,8 (4) | **82,2** (5) |

**Lectura:**
- **XGBoost le gana a la mediana en 11 de 21 escenarios,** casi todos de demanda baja o media (40 % a 75 %), en general por poco: de 1 a 17 s, y 30 s en P3-N055-V02.
- **Pierde por mucho cuando Javier Prado está muy cargado,** en P1 y P2 al 85-100 %: hasta 114 s/veh más, con más colapsos. Esas pérdidas grandes deciden la media.
- **Los dos modelos le ganan al plan actual,** y los dos intervalos quedan enteros por debajo de cero. La mediana gana con un solo plan fijo de 186 s: **su ventaja viene de ser un mejor plan fijo, no de adaptarse a la demanda.** Es lo mismo que se vio en DEV16 y DEV20.
- Entre la mediana y XGBoost, el intervalo cruza el cero: con 11 familias, la ventaja de la mediana no es segura.
- **Es comparación de desarrollo,** con los autos sin calibrar. No es la prueba final (DEV26).

## 7. Paquetes (D5)

| Modelo | Paquete | Carpeta | `model verify` |
|---|---|---|---|
| Mediana | `bundle-median-e30c542da844cb78` (borrador) | `derivados/paquetes/caso-001/20261124T084400Z_aeb555e4` | válido |
| XGBoost | `bundle-xgboost-3cd01bf49cdbe34f` (borrador) | `derivados/paquetes/caso-001/20261124T084403Z_3220625e` | válido |

- **No se congelaron ni se activaron.** `model active` sigue diciendo «No hay modelo activo para este caso».
- **Efecto que hay que saber (H2):** sin modelo activo, `plan estimate` usa por defecto la mediana más reciente compatible. **Desde ahora, en `datos/`, esa es la mediana de DEV25** (ciclo de 186 s), y ya no la de DEV16 (202 s).
  - La demostración del asesor no cambia: usa su propia carpeta, `datos/demo-asesor`, con las copias de DEV16.
  - Para que la demostración use los modelos nuevos hay que copiar estos dos paquetes a esa carpeta. Lo decide el PO.

## 8. Lo que queda (con el OK del PO)

1. **Cierre de DEV24 y DEV25 provisionales:** inspección contra la documentación y acta de cierre.
2. **Una sola carga en la base, con su conciliación.** Incluye los 112 escenarios con sus etiquetas, el conjunto, los dos entrenamientos, la selección y los dos paquetes.
3. **Decisiones del PO:**
   - si la demostración usa los modelos nuevos;
   - qué hacer con el hallazgo H1: una etiqueta tan ruidosa limita lo que cualquier modelo puede aprender. Las opciones son más semillas o un presupuesto de planes mayor en la búsqueda, o aceptar la mediana como estimador.
4. Cuando haya calibración (DEV23 F4): repetir DEV24 y DEV25 con el mismo procedimiento y congelar.

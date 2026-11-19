Escrito para: el Product Owner (qué se decidió y por qué) y el equipo técnico (qué hacer en F1 a F5).

# Acta 2026-11-19: DEV17 · F0 (decisiones, sin código)

- **Tarea:** DEV17, empaquetar un modelo compatible (HU09 y HU14; P0, tamaño M). Dependencias DEV16 y DEV08, cerradas.
- **Fuentes:**
  - documento 02 (DEV17, HU09 y HU10);
  - documento 03 (QA20, QA29 y «Despliegue y reversión»);
  - documento 01 («Aprendizaje y selección», CLI propuesta y ADR08);
  - `schemas/model_manifest.schema.json`;
  - `docs/bd/esquema.toml` (`aprendizaje.modelos` y `control.hitos`);
  - `datos/casos/caso-001/case.json`;
  - las actas de cierre de DEV16 F4 y F5.
- **Autorización:** el PO aprobó el plan de DEV17 con la D1 corregida («ok de acuerdo», 2026-11-19).
- **Datos:** todos sintéticos. Ningún resultado se presentará como observado en Lima.
- **Modelo:** Opus.

## 1. Para qué sirve DEV17

Hoy el modelo elegido en DEV16 está repartido en varias carpetas. DEV17 lo junta en **un paquete cerrado** que DEV18 abrirá para proponer tiempos sin correr SUMO.

El paquete dice qué modelo es y de qué datos salió, para qué caso y reglas sirve, y qué demandas conoce. Un paquete alterado no se abre (QA20 y QA29). DEV17 no corre SUMO y no reconstruye la base.

## 2. Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | **Toda demanda dentro de los límites del caso recibe una propuesta.** Hoy `case.json` admite de 0 a 3 600 veh/h por movimiento. Si alguna entrada queda fuera de lo que el modelo vio en **entrenamiento**, la propuesta sale igual, con un **aviso** que nombra esas entradas. Solo se rechaza una demanda que no es válida: flujo negativo o mayor que el límite del caso, un movimiento que falta o no existe, o una composición que no suma 1 | **Pedido del PO:** el modelo debe aceptar cualquier demanda, también la baja. La documentación pide comprobar el dominio del **caso** (HU10), y se mantiene. Lo aprendido no frena la respuesta: solo avisa que es menos confiable |
| D2 | Se empaquetan **la mediana y XGBoost** de DEV16 | Prueba el paquete con los dos tipos. Cuál se usa lo dice la selección de DEV16 (`selection-4207f71bb29cce5a`, ganó la mediana) |
| D3 | El congelamiento se construye y se prueba, pero **no se congela ningún modelo real** en DEV17. Los paquetes quedan como `draft` | La base exige un protocolo congelado antes del modelo, y el de desarrollo no lo está. El documento deja el congelamiento del modelo definitivo para DEV25 |
| D4 | Cada paquete es una **fila nueva** en `aprendizaje.modelos`, con su identificador, su dominio y la huella del paquete. Las filas de DEV16 no se tocan | Las columnas `dominio` y `huella_paquete` ya existen: **no se reconstruye la base** |
| D5 | El registro del error por vuelta de XGBoost (`aprendizaje.curva_aprendizaje`) queda para DEV25 | Agregarlo obliga a volver a entrenar, y eso cambia los identificadores que usó la selección de DEV16 |
| D6 | El puntero `active_model.json` y la reversión quedan para DEV30, como dice el documento | Fuera del alcance de DEV17 |
| D7 | **Pendientes P2 y P3 de DEV16 entran aquí:** los comandos `model train`, `model select` y `model package`, y el entrenamiento guarda Python y el sistema operativo | Aprobados por el PO al cerrar DEV16 |

## 3. Anotado para fases posteriores (pedido del PO)

El PO quiere que, con poca demanda, el sistema pueda decir que no hace falta cambiar el plan.

- **Ya está en el diseño:** el plan actual compite en cada búsqueda de etiquetas. Cuando gana, la etiqueta es el plan actual y el modelo aprende a proponerlo. En DEV16 ganó 1 de 40 veces (P3 al 95 %) y fue finalista en 3.
- **Falta en los datos:** DEV16 solo tuvo demandas del 55 % al 100 %. El modelo nunca vio poca demanda.

| Dónde | Qué |
|---|---|
| **DEV18** | La respuesta compara la propuesta con el plan actual. Si casi no cambia, dice «mantener el plan actual». El margen lo decide el PO en la F0 de DEV18 |
| **DEV24** | El corpus principal incluye demanda baja (por ejemplo, desde el 10 % o el 20 %) |
| **DEV25** | La selección se rehace con esos datos |

Sin SUMO, la consulta no mide la demora: propone un plan y dice si es el actual o casi igual.

## 4. Diseño del paquete

**El contrato no cambia.** `model_manifest.schema.json` (v1.0.0) ya tiene lo que se necesita:
- identidad, caso, algoritmo, orden de entradas y de salidas, reglas, partición, conjunto y entrenamiento;
- los archivos con su huella;
- el entorno.

Lo que el contrato no tiene va en archivos aparte, dentro del mismo paquete:
- **`dominio.json`:**
  - los límites del caso por movimiento;
  - el mínimo y el máximo de cada entrada en las filas de **entrenamiento**. Nunca validación ni prueba (QA15).
- **`manifiesto.json`:** el de siempre (DEV08). Su huella es la del paquete completo.

**Carpeta:** `datos/derivados/paquetes/<caso>/<fecha>_<huella8>/`, con:
- `model_manifest.json` y `dominio.json`;
- los archivos del modelo, copiados de su entrenamiento: `modelo.json`, y para XGBoost también `xgb_<tramo>.json`;
- `manifiesto.json`.

**Al abrir el paquete se comprueba todo, y si algo no cuadra se rechaza:**

| Qué se comprueba | Si no cuadra |
|---|---|
| Huellas de los archivos | `HASH_MISMATCH` |
| Identificador del paquete, recalculado desde el contenido | `HASH_MISMATCH` |
| Versión del caso y versión de las reglas, contra el caso vigente | `MODEL_INCOMPATIBLE` |
| Orden de entradas y salidas, contra el que se deriva del caso | `MODEL_INCOMPATIBLE` |
| Regresores en JSON nativo; nunca pickle | Se rechaza sin cargarlo |

## 5. Fases

| Fase | Contenido | Modelo |
|---|---|---|
| F1 | `aprendizaje/bundle.py`, parte 1: el manifiesto del contrato, `dominio.json` con su comprobación (D1) y el entorno con Python y sistema operativo (P3). Pruebas | Sonnet (se ejecuta con el de la sesión) |
| F2 | Armar, publicar y abrir el paquete. Congelar (D3), probado solo con datos sintéticos. Pruebas QA20 | Opus |
| F3 | Comandos `model train`, `model select` y `model package` (D7) | Sonnet |
| F4 | Paquetes reales de la mediana y de XGBoost. Comprobar que dan las mismas propuestas que en DEV16. Carga en la base (D4) y conciliación | Sonnet |
| F5 | Seguridad, ensayos de daño, inspección contra la documentación y el caso, y cierre | Opus |

## 6. Aceptación de DEV17

DEV17 se acepta si se cumplen todas:
1. Un paquete alterado de cualquier forma no se abre (QA20 y QA29).
2. Un pickle nunca se ejecuta.
3. Armar dos veces el mismo paquete da los mismos bytes.
4. Los paquetes de la mediana y de XGBoost dan las mismas propuestas que dieron en DEV16, para las 8 familias de validación.
5. Una demanda dentro del caso pero fuera de lo aprendido recibe una propuesta con su aviso.
6. Una demanda inválida se rechaza con su código.
7. La base concilia sin diferencias.

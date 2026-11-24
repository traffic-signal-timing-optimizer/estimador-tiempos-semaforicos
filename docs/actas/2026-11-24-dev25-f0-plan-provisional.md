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

## 4. Revisión previa de DEV24 (punto 1)

Se agrega con su resultado en la sección 5, antes de entrenar.

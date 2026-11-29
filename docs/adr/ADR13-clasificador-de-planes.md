# ADR13: Un tercer candidato que elige un plan completo

- **Estado:** Aceptada el 2026-11-29 por el PO («sí, apruebo la opción A, comienza con el trabajo»)
- **Tipo:** V/P (equipo)
- **Fecha de registro:** 2026-11-29
- **Fuente:** `docs/actas/2026-11-29-dev25-m1-verificacion.md` (opción A) y `docs/actas/2026-11-29-dev25-m1-opcion-a-plan.md` (decisiones A1 a A14)
- **Cambia:** la precisión 5 de ADR05 y la decisión D24 de DEV16 F0, que fijaban solo dos candidatos

## Decisión

La selección de DEV25 compara **tres** candidatos con la misma regla (D17):

1. la **mediana** (ADR05);
2. **XGBoost de regresión**, un regresor por tramo variable (ADR05);
3. **XGBoost que elige un plan completo** (nuevo). Es un clasificador multiclase cuyas clases son los planes que fueron etiqueta en las filas de entrenamiento. Usa solo las entradas resumidas de D11 (b): el flujo que atiende cada tramo variable, calculado desde `case.json`.

El tercero no inventa planes: solo propone planes que ya ganaron en entrenamiento. Pasa por la misma corrección (ADR06), el mismo paquete sin pickle (ADR08) y la misma prueba final (ADR07).

## Motivo

La verificación del 2026-11-29 mostró que XGBoost de regresión predice cada verde por separado. Cuando dos planes buenos son muy distintos, propone uno intermedio que es peor que ambos. Un plan fijo pierde 12 s por vehículo en P4 con tráfico alto. El clasificador elige planes enteros y, en las pruebas internas, redujo a la mitad la pérdida media frente al mejor plan de cada escenario. Es la única mejora comprobada que usa solo los datos existentes.

## Riesgos declarados

- **Se agregó después de ver la validación.** D24 existía para no probar modelos hasta que uno gane por casualidad. Por eso:
  - la regla de selección no cambia;
  - ante un empate en todo, el tercero pierde (orden de costo: mediana, XGBoost de regresión, clasificador);
  - la medida independiente es la prueba final (DEV26), que sigue cerrada.
- **Es sensible a detalles de cálculo.** Se usa la forma de armar los árboles por defecto de la librería (`hist`), la del análisis aprobado. Con árboles `exact`, en una evaluación dejando afuera cada familia, aparece un error de 20,5 s en P2-N050-V01 que con `hist` no aparece.
- **Comete errores grandes de vez en cuando.** Dejando afuera cada familia, tiene 5 o 6 errores de más de 5 s en 90 escenarios. El plan fijo tiene 13.

## Alternativas descartadas

- **Clasificador con las 115 entradas por movimiento:** frágil. En P1-N100-V01 elige un plan que pierde 22,8 s.
- **Ampliar el menú o generar más escenarios:** unas 17 a 18 h de máquina, con beneficio incierto (acta de verificación, §5).

## Impacto

- **Código:** `aprendizaje/` (un módulo nuevo y la selección con tres candidatos), `app/` y `cli/` (`model train --algorithm xgboost_plan`), y el paquete.
- **Contrato `model_manifest`:** pasa a 1.1.0, que admite `xgboost_plan_choice`. Los paquetes 1.0.0 siguen valiendo, y los de la mediana y XGBoost de regresión se siguen armando en 1.0.0, con los mismos bytes.
- **Base de datos:** el esquema vigente no admite el nuevo algoritmo; la carga lo rechaza con su motivo. El cambio de esquema queda pendiente, junto con la carga de los resultados con M1.

## Aceptación

- La precisión 5 de ADR05 pedía el acuerdo del asesor. El 2026-11-27 el PO ordenó decidir sin consultar al asesor por ahora; esta ADR la acepta el PO, y se informará al asesor.
- La prueba final no se abrió.

## Prueba de aceptación

- QA19 con tres candidatos.
- Con dos candidatos, la selección da lo mismo que antes, con el mismo registro.
- Reentrenar da los mismos archivos, byte a byte.
- El paquete se rechaza si se altera.
- QA15: alterar una etiqueta de la prueba no cambia nada.

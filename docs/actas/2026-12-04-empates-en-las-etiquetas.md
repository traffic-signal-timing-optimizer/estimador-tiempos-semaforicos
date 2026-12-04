Escrito para: el Product Owner (si conviene cambiar cómo se ordenan los empates) y el equipo técnico (qué se midió y cómo repetirlo).

# Acta: ¿aprende mejor el modelo si los empates se ordenan con otro criterio?

- **Pedido del PO:** «ok ejecuta A». La opción A era ordenar los empates entre planes para que el modelo no repita tanto el de 193 s.
- **Datos:** sintéticos (DEV24-M1). No se simuló nada y **no se leyó ningún escenario de prueba en las comparaciones**.

## 1. Conclusión

**No se adopta ningún cambio.** Ninguna de las cuatro formas de ordenar los empates cumple los criterios fijados antes de ver los resultados. El programa, el modelo activo y la base quedan como estaban.

## 2. Corrección a lo que se le dijo al PO

La propuesta decía que faltaba una regla de desempate. **La regla ya existía:** a 2 s o menos del mejor, gana el plan con menos cola y después el de menos detenciones (`referencias/selection.py`). Lo que se probó es si otro criterio enseña mejor.

## 3. Cómo se midió

- **Script:** `scripts/empates_etiquetas.py`. Las variantes y los criterios se guardaron en git antes de correrlo (`ad5a698`). Después solo se cambió la forma de obtener el valor t, que mueve 0,01 s cuatro límites de intervalo.
- **Modelo:** el mismo del activo (4 entradas, configuración `plan-d2-n050`). Solo cambia el plan que se le enseña.
- **Empate:** planes sin colapsos a 2 s o menos del mejor con 3 semillas. En 30 de los 68 escenarios de entrenamiento hay más de uno.
- **Medida principal:** dejar afuera cada familia de entrenamiento (34) y comparar la demora del plan elegido, con las mismas semillas.
- **Para adoptar una variante:** intervalo del 95 % entero bajo cero, no más colapsos y, en validación, no más de 0,5 s sobre lo actual.

## 4. Resultado

| Criterio entre los empatados | Demora menos la actual (s/veh), 34 familias | Peor error (s/veh) | Veces que repite el plan más usado | Validación: menos la actual (s/veh) | ¿Cumple? |
|---|---|---|---|---|---|
| Actual (menos cola) | — | 7,8 | 57 de 68 | — | — |
| El mejor en general | 0,00 | 7,8 | 57 de 68 | 0,00 | No: elige igual |
| El ciclo más corto | +5,66 (−2,44 a +13,75) | **123,6** | 27 de 68 | −1,02 (−2,26 a +0,23) | No |
| El mejor entre escenarios vecinos | +2,66 (−3,16 a +8,48) | **101,1** | 48 de 68 | −0,25 (−1,38 a +0,88) | No |
| Enseñar todos los empatados | −0,34 (−0,80 a +0,12) | 6,3 | 44 de 68 | −0,12 (−1,08 a +0,84) | No: el intervalo incluye el cero |

- **El ciclo más corto es una trampa.** En validación acierta el mejor plan en los 22 escenarios. Dejando afuera las familias P2-N060 y P2-N065 elige el plan de 121 s y cada vehículo espera de 79 a 124 s más. Varía más, pero con un riesgo inaceptable.
- **Enseñar todos los empatados** es lo más prometedor: repite menos y no empeora el peor caso. La mejora (0,3 s) no se distingue del azar.

## 5. Qué significa

- **Los empates explican las etiquetas contradictorias, pero casi no cuestan demora.** En promedio, el modelo actual pierde 1,03 s por vehículo frente al mejor plan del menú (dejando afuera cada familia). Es todo lo que se podría ganar en estos escenarios.
- **La pérdida de la prueba final está en otro lado:** la punta de la tarde al 95 y 100 % (8,2 y 16,9 s/veh, acta de DEV26). El entrenamiento de ese patrón llega al 90 %, así que ordenar empates no lo arregla.

## 6. Límites

- La búsqueda usa 3 semillas por plan. La validación ya se miró en tareas anteriores y solo tiene 11 familias.
- El criterio no se cambió después de ver los resultados.

## 7. Lo que queda por decidir

Agregar ejemplos solo donde está la pérdida: la punta de la tarde entre el 90 y el 100 %. Como ese hueco se conoce por la prueba ya abierta, un modelo nuevo exige una prueba final nueva, con escenarios y semillas que no se hayan usado.

Salida completa: `datos/reportes/empates/resultado.txt` (fuera de git).

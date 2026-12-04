Escrito para: el Product Owner (si conviene entrenar con más ejemplos de la punta de la tarde) y el equipo técnico (qué se hizo y cómo repetirlo).

# Acta: más ejemplos de la punta de la tarde entre el 90 y el 100 %

- **Pedido del PO:** «ok ejecuta la opción B más pequeña».
- **Datos:** sintéticos, con los vehículos de SUMO sin calibrar.

## 1. Por qué

En la prueba final de DEV26, el modelo perdió sobre todo en la punta de la tarde muy cargada: 8,2 s/veh con el 95 % de la demanda y 16,9 s/veh con el 100 %. Los ejemplos de entrenamiento de ese patrón llegan solo al 90 %. El modelo no tuvo de dónde aprender lo que pasa después.

## 2. Qué se agrega

| Punto | Decisión |
|---|---|
| Escenarios | 12: seis niveles (91, 93, 94, 96, 97 y 99 %) con dos variantes cada uno. Solo punta de la tarde (P3) |
| Para qué se usan | **Solo para entrenar.** El 95 y el 100 % fueron escenarios de prueba: no se repiten ni se usan |
| Etiquetado | Igual que DEV24-M1: mismo menú de 41 planes, regla `selection-1.1.0`, protocolo `CASO001_DEV24_M1`, tipos `tipos-m1.json` y semillas. Son 162 simulaciones por escenario |
| Dónde | `datos/ampliacion-p3/`, aparte. **No cambian** la base de datos, el modelo activo, la demostración ni los conjuntos publicados |
| Demandas | Especificación en `docs/ampliacion-p3/especificacion.json`, semilla maestra 36 |

Guiones: `scripts/ampliacion_p3.py` (crear y etiquetar) y `scripts/ampliacion_p3_evaluar.py` (comparar).

## 3. Cómo se decide (fijado antes de simular)

Se compara el mismo clasificador del modelo activo, entrenado con los 68 escenarios de hoy y con los 68 más los nuevos. Ningún escenario se evalúa con un clasificador que haya visto a su familia. La medida es la demora en las 3 semillas de búsqueda.

Vale la pena un modelo nuevo solo si cumple todo:

1. En las 6 familias nuevas, la demora baja y el intervalo del 95 % queda entero bajo cero.
2. En las 34 familias de antes, la diferencia media no pasa de +0,5 s/veh.
3. En validación, la diferencia media no pasa de +0,5 s/veh.
4. En ningún grupo elige más planes con colapso que hoy.

**Me detengo** si un escenario tiene problemas de evidencia. Si más del 5 % de los planes colapsa al azar (en 1 o 2 de sus 3 semillas) o algún escenario queda sin etiqueta, se informa al PO antes de sacar conclusiones.

**Cumplir no reemplaza al modelo activo.** El hueco se conoció por una prueba ya abierta, así que un modelo nuevo necesita una prueba final nueva, con escenarios y semillas sin usar. Esa es una decisión aparte del PO.

## 4. Resultado

**No se cambia el modelo.** Se cumplen dos de los cuatro criterios.

| Criterio | Ampliado menos hoy (s/veh) | ¿Cumple? |
|---|---|---|
| 1. Familias nuevas (6) | −3,83 (−9,14 a +1,48) | **No:** el intervalo incluye el cero |
| 2. Familias de antes (34) | +2,62 (−3,21 a +8,44) | **No:** pasa de +0,5 |
| 3. Validación (11) | 0,00: elige los mismos planes | Sí |
| 4. Más colapsos | 0 en los tres grupos | Sí |

**Los ejemplos nuevos enseñan algo donde faltaban:**

- El modelo de hoy elige el plan de 193 s en los 12 escenarios nuevos y pierde 5,3 s/veh frente al mejor plan. El ampliado pierde 1,5.
- La ganancia está del 96 % para arriba: en los 6 escenarios del 96, 97 y 99 % el ampliado elige el de 187 s y baja entre 3,0 y 14,0 s/veh.
- Entre el 91 y el 94 % no hay ganancia: un escenario mejora 4,1 s, otro empeora 4,9 y cuatro quedan igual.

**Pero el modelo ampliado se vuelve riesgoso en otro lado:**

- El error está en una sola familia, la punta de la mañana al 100 % (`P2-N100`). Cuando se la deja afuera, el ampliado elige el plan de 172 s y cada vehículo espera de 93 a 101 s más. El modelo de hoy, en la misma situación, elige bien.
- Con los 68 ejemplos completos esa familia sí está en el entrenamiento, así que no es seguro que el error aparezca en uso. Muestra que, en demandas altas sin un ejemplo parecido, el clasificador puede elegir un plan muy malo.
- Sin esa familia, las otras 33 darían −0,24 s/veh. Este cálculo se hizo después de ver el resultado: **sirve para entender, no para aprobar.**

## 5. Calidad del etiquetado

- 12 de 12 escenarios con plan de referencia y ningún problema de evidencia. Fueron 1,6 h de simulación, más la verificación de cada escenario.
- **Colapsos al azar: 38 de 492 planes (7,7 %), por encima del 5 % fijado.** En los escenarios anteriores del 90 % para arriba (sin la prueba) fue 3,7 %.
- **Efecto en las etiquetas:** en un solo escenario (`P3-N091-V01`) se descartó por azar un plan que, sin la semilla colapsada, iguala al mejor (46,2 s/veh los dos). No cambia la conclusión.
- **Ruido de las 3 semillas:** en ese mismo escenario, la etiqueta (193 s) da 52,8 s/veh con las 3 semillas de búsqueda y 46,2 con las 13 finales. La comparación usa las 3 semillas porque son las únicas que tienen todos los planes.

## 6. Qué queda

- El modelo activo, la base y la demostración no cambiaron. Los 12 escenarios quedan en `datos/ampliacion-p3/`, sin cargar en la base.
- **Si el PO quiere seguir,** lo que falta son ejemplos de demanda alta en los otros patrones, sobre todo la punta de la mañana, además de estos 12. Después harían falta otra comparación con criterios fijados antes y una prueba final nueva.

Salida completa: `datos/reportes/ampliacion-p3/resultado.txt` (fuera de git). `resultado-b54ca29.txt` es la primera corrida; la única diferencia es la lista de escenarios que cambian de plan.

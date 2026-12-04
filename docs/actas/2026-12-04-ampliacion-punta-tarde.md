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

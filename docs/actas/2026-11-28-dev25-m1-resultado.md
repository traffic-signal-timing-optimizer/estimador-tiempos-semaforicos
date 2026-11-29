Escrito para: el Product Owner y el equipo técnico.

# Acta 2026-11-28: DEV25-M1 (entrenar y elegir con la simulación corregida)

## 1. Qué se hizo

Se repitió DEV25 con las etiquetas de DEV24-M1 (motos al centro del carril, regla `selection-1.1.0`). Por orden del PO («sí, apruebo, sigue con DEV25-M1»), sin asesor y con datos sintéticos.

| Paso | Resultado |
|---|---|
| Conjunto de datos (`scripts/dev25_conjunto.py --protocolo-id CASO001_DEV24_M1`) | `derivados/conjuntos/caso-001/20261129T023618Z_9cd204ac`: 68 filas de entrenamiento y 22 de validación, **0 excluidas** (con las etiquetas provisionales eran 3). La prueba no se usó |
| Entrenamiento de la mediana | `training-8677e4381e5f6923`; error medio en entrenamiento 5,28 s |
| Entrenamiento de XGBoost | `training-2b3795e55f2aa667`; error medio en entrenamiento 4,13 s |
| Selección en SUMO (`model select`, `configs/seleccion/dev25-m1.json`, commit `c594430`) | 66 propuestas, 858 simulaciones, unos 25 min. `selection-e7becabad3cccffe`, carpeta `derivados/selecciones/caso-001/20261129T030717Z_5a0e293b` |
| Paquetes y verificación (`model package`, `model verify`) | Borradores válidos, sin congelar ni activar: mediana `bundle-median-f263313caea927dd` y XGBoost `bundle-xgboost-d6d2f44d67bd8a9f` |

La base de datos no se tocó. `model active` sigue diciendo «No hay modelo activo para este caso».

## 2. Resultado de la selección (22 escenarios de validación, 13 semillas cada uno)

| | Mediana | XGBoost | Plan vigente |
|---|---|---|---|
| Demora media (s/veh) | 45,8 | 46,1 | 74,9 |
| Error de los verdes (s) | 6,33 | 5,19 | 13,63 |
| Semillas con colapso (de 286) | 2 | 1 | 1 |
| Propuestas | 22 aceptadas | 22 corregidas | — |

**Ganador: XGBoost.** Factibilidad y cobertura empatan al 100 %; la demora simulada empata (diferencia de 0,32 s, intervalo de −0,84 a +1,38 s, dentro del margen de 2 s); decide la precisión: XGBoost se equivoca 1,14 s menos en los verdes (margen de 1 s).

- **Las «correcciones» de XGBoost** son solo el redondeo a segundos enteros (regla PLAN-03); los cambios son de menos de 0,5 s (máximo 0,47 s; corregido el 2026-11-29).
- **Frente al plan vigente** los dos bajan la demora unos 29 s (intervalos de −50 a −12 s). Con las etiquetas anteriores eran 28 y 18 s.
- **Cambió el ganador:** en DEV25 provisional ganó la mediana, por 10 s de demora. Aquella diferencia venía del ruido de las motos: con la simulación corregida los colapsos pasaron de 28, 43 y 38 de 273 semillas (21 escenarios) a 2, 1 y 1 de 286 (22 escenarios; denominador corregido el 2026-11-29).

## 3. Hallazgo: un plan fijo casi siempre basta; adaptarse importa en P3 y P4 (corregido el 2026-11-29)

> **Corrección.** La primera versión de esta sección afirmaba tres cosas que la verificación del 2026-11-29 (acta `2026-11-29-dev25-m1-verificacion`) mostró falsas:
> - que las etiquetas casi no dependen de la demanda: sí dependen, según el patrón;
> - que el menú de planes es muy parecido: tiene ciclos de 121 a 235 s;
> - que la demanda varía poco de forma: los 4 patrones reparten el tráfico de manera distinta y cambian el mejor plan.
>
> El texto original se conserva abajo solo como registro; las cifras de los dos primeros puntos siguen siendo correctas.

- **La mediana propone el mismo plan en los 22 escenarios** (t1 100, t3 34, t5 25 y t7 10 s) y aun así empata con XGBoost en demora.
- **En los 112 escenarios etiquetados solo hay 6 planes ganadores distintos.** El plan 100/34/25/10 (`cand-404b0e2e08877fad`) gana en 69 (62 %). Por nivel de demanda gana en 22 de 40 con 35 % a 55 %, en 22 de 32 con 60 % a 75 % y en 25 de 40 con 80 % a 100 %.

**Lo que significa:** la mayor parte de la mejora frente al plan vigente (de 75 a 46 s/veh) viene de **un plan fijo mejor**, no de adaptarse a la demanda. Con estos datos, XGBoost no demuestra superar a un plan constante en demora simulada; solo lo supera en precisión de los verdes. Esto se declara como resultado y no se oculta.

**Posibles causas** (sin comprobar): el menú de 41 planes es muy parecido entre sí; la búsqueda usa 40 planes por escenario; y con un solo cruce la demanda varía poco en forma (solo cambia el nivel y cuatro patrones).

## 4. Limitaciones

- La selección usa solo 22 escenarios (11 familias), así que los intervalos son anchos.
- Datos sintéticos y tipos de vehículo sin calibrar. Las motos van al centro del carril, sin zigzag; la espera del giro de la red cabe unos 15 vehículos, frente a unos 30 en la calle.
- Etiquetado: 73 de 4 592 planes colapsaron al azar, y a lo sumo 1 etiqueta de 112 se vio afectada (acta DEV24-M1 §7).
- Todo es provisional. No se congela ni se activa ningún modelo.

## 5. Pendientes

- **Decidir qué hacer con el hallazgo de la sección 3.** Las opciones están verificadas en el acta 2026-11-29-dev25-m1-verificacion; las de ampliar el menú o la variedad de la demanda quedan descartadas por ahora.
- DEV26 (prueba), DEV29, push y correcciones de TB2 que citan resultados provisionales de DEV24 y DEV25.

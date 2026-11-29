Escrito para: el Product Owner, que pidió revisar y verificar la recomendación anterior, y el equipo técnico.

# Acta 2026-11-29: DEV25-M1 · verificación de la recomendación

## 1. Pedido del PO

«Necesito que analices una vez más tu recomendación, recuerda que debe verificar todas tus ideas y que estén enfocados a la mejora u optimización de lo que ya se tiene hasta ahora. Antes de darme la respuesta recuerda hacer una revisión extra para estar completamente seguros que no hayas omitido nada».

La recomendación revisada (acta 2026-11-28-dev25-m1-resultado) era: simular 3 a 4 h para medir el margen y, según eso, ampliar el menú de planes o la variedad de la demanda.

## 2. Cómo se verificó

- **Solo lectura y sin simular nada nuevo.** Todo sale de `scripts/dev25_m1_margen.py` (commit `e02c656`), que usa las corridas existentes:
  - los 41 planes con 3 semillas en cada escenario;
  - los 3 finalistas con 13 semillas;
  - la selección de DEV25-M1, con 13 semillas.
- **Las dos etapas son comparables.** Las 182 semillas que se repiten entre DEV24-M1 y la selección dan exactamente la misma demora.
- **La prueba.** El 2026-11-28 y el 2026-11-29 miré las etiquetas de los escenarios de prueba en dos revisiones: el control de colapsos y la tabla de ganadores por patrón. No miré ningún resultado de un modelo en la prueba. Todas las conclusiones de esta acta están recalculadas **sin la prueba**; solo el control de calidad de la sección 3.5 la incluye.
- **Elección con la validación a la vista.** El clasificador de 4 entradas (sección 3.8) lo armé después de ver un error del clasificador de 115 entradas en la validación. Por eso sus cifras de validación son algo optimistas: la medida independiente será DEV26.

## 3. Resultados verificados

**3.1 Menú.** Es el mismo para los 112 escenarios: 41 planes, con ciclos de 121 a 235 s.

**3.2 Pérdida de usar siempre el plan fijo** 100/34/25/10 (`cand-404b0e2e08877fad`), frente al mejor plan de cada escenario, en entrenamiento y validación. Promedio: 2,18 s/veh (4,9 %).

| Patrón | Tráfico bajo (menos de 75 %) | Tráfico alto (75 % o más) |
|---|---|---|
| P1 (JP equilibrado) | 0,56 s | 0,00 s |
| P2 (JP hacia el oeste dominante) | 0,35 s | 0,00 s |
| P3 (JP hacia el este dominante) | 2,34 s | 0,44 s |
| P4 (Los Frutales reforzado) | 2,17 s | **12,00 s** (hasta 22,7 s) |

**3.3 Validación** (22 escenarios, 13 semillas):

| | Demora media (s/veh) |
|---|---|
| Mejor plan de cada escenario (etiqueta) | 44,92 |
| Mediana (plan fijo) | 45,78 |
| XGBoost (regresión) | 46,10 |
| Plan vigente | 74,90 |

- La mediana es 0,86 s peor que la etiqueta (IC de 0,13 a 1,60 s).
- XGBoost es 1,18 s peor que la etiqueta (IC de 0,02 a 2,35 s).
- **La validación no tiene P4 con tráfico alto.** Por eso, con el menú actual, ningún modelo podría superar a la mediana en ella por más de 0,86 s, y el margen de empate de la selección es de 2 s.

**3.4 Planes fuera del menú.** Las propuestas de XGBoost, que no están en el menú, superan a la etiqueta en 8 de 22 escenarios, con diferencia segura en 5 (de 0,8 a 2,5 s). El menú deja algo de mejora sin aprovechar, pero poca.

**3.5 Colapsos al azar.** En 3 de 112 escenarios, un plan descartado por un colapso al azar superaba al mejor plan elegible: P1-N040-V01, P3-N075-V02 y P4-N100-V02 (este es de prueba). En P3-N075-V02 está comprobado con 13 semillas.

**3.6 Variantes.** En 16 de 45 familias, las dos variantes, que son casi iguales, tienen etiquetas distintas. Cuando dos planes son casi igual de buenos, el ganador cambia casi por azar.

**3.7 Por qué XGBoost no aprende la adaptación:**
- Predice cada verde por separado. Cuando los buenos planes son muy distintos entre sí, propone un plan intermedio que es peor que ambos. Ejemplo: en P4-N040-V02 propone 86/33/28/9, con 40,1 s; el plan fijo da 36,4 s y la etiqueta 34/24/34/5 da 33,4 s.
- En la validación cruzada, las 12 configuraciones quedan a menos de 0,5 s; gana la más simple, con 5,26 s, que es casi igual a la mediana (5,28 s).

**3.8 Un modelo que elige un plan completo**, entre los planes que ganaron en entrenamiento (XGBoost multiclase). La pérdida es frente al mejor plan de cada escenario.

| Prueba | Plan fijo | Con las 115 entradas | Con las 4 entradas resumidas (flujo atendido por t1, t3, t5 y t7; 4 configuraciones) |
|---|---|---|---|
| Validación cruzada en entrenamiento | 2,55 s | 0,63 s | 0,67 a 0,76 s |
| P4 con tráfico alto, en esa validación cruzada | — | 0,00 s | 0,00 s |
| Dejando afuera cada familia | 2,30 s (peor caso 22,7) | 1,15 s (peor caso 24,6) | 0,80 a 1,04 s (peor caso 9,2) |
| Validación con 13 semillas | 45,78 s | 46,23 s | 45,26 a 45,61 s (plan fijo 46,01 y mejor plan 45,15, en los 21 escenarios con dato) |

- **Con 115 entradas es frágil.** En P1-N100-V01 elige 72/35/33/8 y pierde 22,8 s; el error persiste aunque P1-N095 esté en el entrenamiento, y un umbral de confianza no lo evita.
- **Con 4 entradas no comete errores caros**, en ninguna de las 4 configuraciones. Su peor caso, 9,2 s en P3-N075-V02, es un artefacto del colapso al azar de la sección 3.5.
  > **Corrección del 2026-11-29 (al implementar la opción A; acta `2026-11-29-dev25-m1-opcion-a-plan`, §1).** Esta frase es imprecisa:
  > - dejando afuera cada familia, el clasificador de 4 entradas tiene de 5 a 6 errores de más de 5 s en 90 escenarios, frente a 13 del plan fijo; lo correcto es que no comete errores de más de 10 s, y el plan fijo comete 5;
  > - además, el resultado depende de cómo se arman los árboles: con el método `exact` aparece un error de 20,5 s en P2-N050-V01, y en validación con 3 semillas empata con el plan fijo. Con `hist`, el método de este análisis, no ocurre.
- **Más datos ayudan; más variantes, no.** En la curva de aprendizaje, con el 50, el 75 y el 100 % de las familias, la pérdida baja de 3,45 a 1,66 y a 0,63 s. En cambio, entrenar con una sola variante por familia da menos pérdida (0,73 a 0,80 s) que con las dos (1,15 s).

## 4. Afirmaciones mías que resultaron falsas o imprecisas

| Afirmación | Lo verificado |
|---|---|
| «Las etiquetas casi no dependen de la demanda» | Dependen del patrón: en P1 y P2 casi no cambian; en P3 y P4 sí, de forma ordenada |
| «El menú de 41 planes es muy parecido entre sí» | Ciclos de 121 a 235 s y verdes de JP de 31 a 105 s |
| «La demanda varía poco de forma» | Los 4 patrones reparten el tráfico de JP en 43/44, 53/35 y 34/54 %, y P4 refuerza Los Frutales, que pasa de 12–13 % a 18 % |
| «Hay que simular 3 a 4 h para medir el margen» | No hacía falta: el margen se midió con las corridas existentes, en 0 h de máquina |
| «A lo sumo 1 etiqueta afectada por colapsos al azar» (acta DEV24-M1, §7) | Hasta 3 de 112; corregido en esa acta |
| «28, 43 y 38 de 286 semillas» (acta DEV25-M1, §2) | Eran 273 semillas; corregido |
| «Correcciones de 0,0 a 0,4 s» (acta DEV25-M1, §2) | Hasta 0,47 s; corregido |

## 5. Opciones

| Opción | Qué es | Costo | Evidencia |
|---|---|---|---|
| **A (recomendada)** | Agregar como tercer candidato un XGBoost que **elige un plan completo** entre los que ganaron en entrenamiento, con las 4 entradas resumidas. La selección decide con la regla de siempre | Mi trabajo, 12 a 20 h: cambios en unos 10 archivos del programa, pruebas y documentos. Máquina, 1 a 2 h: la selección con 3 candidatos, unas 1 150 simulaciones (unos 35 min), y la batería de pruebas | Mejor que el plan fijo en las 4 pruebas internas y en las 4 configuraciones; quita la pérdida de 12 s en P4 con tráfico alto; usa solo datos existentes |
| B | Ir a DEV26 con XGBoost tal como está e informar por separado la mejora de un plan fijo y la de adaptarse | 0 h ahora; 1 a 2 h dentro de DEV26 | El modelo queda a 1,18 s de la etiqueta y 29 s mejor que el plan vigente; la adaptación no se demuestra |
| Descartada | Simular para medir el margen | 3 a 4 h | Innecesaria (sección 4) |
| Descartada por ahora | Más escenarios | Unas 17 h de máquina por 104 escenarios nuevos | La curva de aprendizaje es favorable, pero más variantes empeoraron; beneficio incierto |
| Descartada por ahora | Afinar el menú | Unas 18 h de máquina para reetiquetar, más cambios en el programa | Gana de 0,8 a 2,5 s en 5 de 22 escenarios |

**Condiciones de la opción A:**
- Es un cambio de diseño. El modelo pasa de «regresión, 119 entradas → 4 salidas» a sumar un clasificador de 4 entradas. Hay que actualizar el texto de la tesis y la figura 8.
- La base de datos solo admite 'median' y 'xgboost_per_output'. Cargar este nuevo tipo exige cambiar el esquema; queda pendiente, como el resto de lo hecho con M1, que tampoco se ha cargado.
- Con la regla actual probablemente sería el elegido. Empata en demora (menos de 2 s de diferencia) y se equivoca menos en los verdes: unos 3,9 s frente a 5,19, según un cálculo a partir de sus elecciones en validación.
- Solo elige entre los planes que ya ganaron, así que no propone planes nuevos.

## 6. Decisión

El PO aprobó la opción A el 2026-11-29 («sí, apruebo la opción A, comienza con el trabajo»). Plan y decisiones: acta `2026-11-29-dev25-m1-opcion-a-plan` y `docs/adr/ADR13-clasificador-de-planes.md`.

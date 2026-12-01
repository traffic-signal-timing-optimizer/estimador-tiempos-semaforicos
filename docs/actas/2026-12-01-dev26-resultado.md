Escrito para: el Product Owner y el equipo técnico. Resultado de la prueba final de DEV26, leído después de abrirla.

# Acta 2026-12-01: DEV26 · resultado de la prueba final

- **Datos:** sintéticos (escenarios M1, sin calibrar). **Decide:** el PO con Claude, sin asesor. Ningún número de esta acta es evidencia del cruce real.
- **Apertura:** hito `hito-20261201T184040Z-53656ae0` (acta `2026-12-01-dev26-apertura`, commit `2a210e1`). Al abrir, la lectura pasó de 0 a 156 indicadores.
- **Experimento:** `DEV26-FINAL/20261201T175341Z_9ad046a1`, con 22 escenarios de prueba en 11 familias, semillas 3001 a 3013 y 286 pares por comparación.
- **Cómo se mide:**
  - La demora es la diferencia media del modelo menos la referencia, en segundos por vehículo. Un número negativo significa que el modelo demora menos.
  - El intervalo es del 95 %, con 2000 réplicas y semilla 26. Promedia semillas, luego escenarios de la familia, y después las familias con el mismo peso.

## 1. Comparaciones principales (E4)

| Modelo frente a | Diferencia de demora | Intervalo 95 % | Lectura |
|---|---|---|---|
| **Plan vigente** | **−17,5 s/veh** | −36,0 a −6,3 | El modelo demora menos; el intervalo queda entero por debajo de cero |
| **Mediana** | **−1,2 s/veh** | −3,0 a 0,0 | No se distingue en conjunto: el intervalo llega a cero |

### Plan vigente

- El modelo gana en 10 de 11 familias, por 4,5 a 14,5 s/veh. Pierde en una, `P3-N100`, por 4,3 s/veh.
- El promedio de −17,5 está inflado por una familia. En `P2-N090`, el plan vigente se satura (165 s/veh, frente a 60 con el modelo). Sin esa familia, la ventaja media es de unos −8,9 s/veh.
- Cola y detenciones van en el mismo sentido:
  - cola, −11,2 veh, con intervalo de −22,8 a −4,3;
  - detenciones, −0,10 por vehículo, con intervalo de −0,20 a −0,03.

### Mediana

- En 9 de 11 familias, el modelo elige **el mismo plan que la mediana**, y la diferencia es exactamente cero. Por eso el intervalo toca cero.
- Solo elige otro plan en dos familias de demanda P4:
  - en `P4-N035` gana por 4,5 s/veh;
  - en `P4-N100` gana por 8,3 s/veh.
- Coincide con lo visto en DEV25-M1: un plan fijo es casi óptimo en P1 y P2, y la adaptación se gana en la demanda P4 alta.

## 2. Comparaciones que se informan

| Modelo frente a | Diferencia de demora | Intervalo 95 % | Lectura |
|---|---|---|---|
| Búsqueda (el mejor plan encontrado escenario por escenario) | +3,1 s/veh | +0,7 a +6,5 | El modelo queda por detrás de la búsqueda. La distancia está casi toda en P3 alta: `P3-N100`, +16,9; `P3-N095`, +8,2 |
| XGBoost por tramo (exploratorio) | +1,1 s/veh | −1,1 a +3,8 | No se distinguen |
| Webster (`webster-solapes-v1`, parámetros v2 provisionales) | sin valor | — | **No aplicable en los 22 escenarios** |

### Webster

- Su fórmula da ciclos de 45 a 103 s, y el caso solo admite de 120 a 240 s. En dos escenarios, además, su verde no alcanza los mínimos.
- Como decidió DEV15 (D6) y repite E2, no se recorta ni se corrige: se informa como «no aplicable».

## 3. Calidad de las corridas

- **Simulaciones:** 1 027, todas terminadas.
- **Estado de las corridas:**
  - 951 limpias;
  - 68 con un incidente aislado;
  - 8 con atasco.
- **Los 8 atascos** se reparten entre varias alternativas, y ninguna los concentra:
  - plan vigente, 2;
  - mediana, 3, de los cuales 2 eran el mismo plan del modelo;
  - modelo, 2;
  - búsqueda, 1;
  - XGBoost, 1.

## 4. Indicadores de la tesis (I10 a I15)

Esta sección se agregó el mismo 2026-12-01, después de la primera versión del acta (commit `e22009e`). Esa versión daba las diferencias en segundos, pero le faltaban I10, I13 e I14 y los porcentajes con que la tesis fija sus metas (TB2, Tabla 3). Las cifras salen de los mismos archivos de la prueba: nada se volvió a simular.

- **Cómo se calculan:** con la fórmula de la tesis y la misma agregación de la sección 1: semillas, luego escenarios de la familia, y después familias con el mismo peso.
- **Cómo se repiten:** con `scripts/dev26_indicadores.py`, que solo lee la comparación publicada.
- **Dónde se ven:** I10, I13 e I14 también están en la página de resultados de la comparación, en `datos/reportes/comparaciones/caso-001/20261201T205703Z_9ad046a1/informe.html` (huella `e72a5b3a…be30ff33`).

| Indicador | Meta | Resultado | ¿Cumple? |
|---|---|---|---|
| I10 Factibilidad de los planes | ≥ 95 % | 22 de 22 planes del modelo cumplen todas las restricciones tal como salieron, sin corregir: **100 %** | Sí |
| I11 Reducción de la demora frente al plan vigente | ≥ 10 % | Plan vigente 65,92 s/veh; modelo 48,39 s/veh: **26,6 %** | Sí |
| I12 Cercanía a la búsqueda | ≤ 5 % | Búsqueda 45,26 s/veh; modelo 48,39 s/veh: el modelo demora **6,9 %** más | **No** |
| I13 Precisión de los tiempos (error medio frente a la búsqueda) | ≤ 5 s | Ciclo **11,3 s**. Verdes: Frutales norte 3,5; Frutales sur 3,3; JP este-oeste **13,5**; JP oeste-este flecha 3,5; JP oeste-este recto **13,3** | **No** (ciclo y los dos verdes de JP) |
| I14 Ahorro de tiempo de cálculo | ≥ 100 veces | Búsqueda unos 1 384 s por escenario (estimado); modelo 0,28 s por escenario, con estimación y verificación: **unas 4 900 veces** | Sí |
| I15 Colas y detenciones | No mayor que el plan vigente ni que Webster | Frente al plan vigente: cola **−27,8 %**, detenciones **−13,0 %**. Frente a Webster: no se puede calcular | En parte |

### Detalle

- **I10:** la mediana también tuvo 22 de 22 planes sin corregir. XGBoost por tramo necesitó corrección en los 22, y después de corregirlos quedaron todos válidos.
- **I11, por familia:** la reducción va de −7,0 % a 63,3 %.
  - Supera el 10 % en 9 de 11 familias.
  - Queda por debajo en `P3-N095` (7,6 %) y en `P3-N100` (−7,0 %, donde el modelo demora más).
  - El 63,3 % es de `P2-N090`, la familia en que el plan vigente se satura (sección 1).
- **I12, por familia:**
  - Es 0 % en las 5 familias P1 y P2, porque allí el modelo elige el mismo plan que la búsqueda en los dos escenarios.
  - En `P4-N035` también da 0,0 %: coinciden en un escenario y, en el otro, el plan del modelo demora prácticamente lo mismo que el de la búsqueda.
  - Queda bajo el 5 % en `P3-N070` (+2,7 %).
  - Lo supera en `P4-N050` (+7,1 %), `P4-N100` (+8,0 %), `P3-N095` (+17,7 %) y `P3-N100` (+34,3 %).
  - Por lo tanto, el incumplimiento viene de P3 alta y de P4 a partir del 50 %.
- **I13:** el error grande está en el ciclo y en los dos verdes largos de JP. El modelo eligió un plan de 193 s en 18 de los 22 escenarios, y la búsqueda encontró ciclos de 121 a 202 s. Para comparar, la mediana tiene un error de ciclo de 13,2 s y XGBoost por tramo uno de 12,2 s.
- **I14:**
  - **La búsqueda** usó 3 564 simulaciones para los 22 escenarios. No se registró su tiempo: se estima multiplicando por el tiempo medio de una simulación de esta prueba (8,54 s), lo que da 30 448 s.
  - **El modelo** tarda 0,28 s por escenario, que es la media de sus 22 consultas (entre 0,26 y 0,33 s) e incluye estimar el plan y verificar las restricciones.
  - **Con la consulta más lenta,** la razón sigue siendo de unas 4 200 veces.
  - **No incluye** el costo inicial de etiquetar el entrenamiento: 11 016 simulaciones, cuyo tiempo tampoco se registró.
- **I15:**
  - **Frente al plan vigente,** la cola baja de 40,4 a 29,2 veh y las detenciones de 0,79 a 0,69 por vehículo.
  - **Familias que empeoran:**
    - en cola, solo `P3-N100` (+2,2 %);
    - en detenciones, `P3-N100` (+8,8 %) y `P4-N035` (+6,8 %).
  - **Frente a Webster** no hay comparación, porque no fue aplicable en ningún escenario (sección 2). Por eso, la mitad de I15 que pide Webster queda sin evaluar.

### Lectura

- **Se cumple el indicador principal.** La tesis dice que el indicador principal del objetivo general es I11, acompañado de I10, y los dos se cumplen con datos sintéticos.
- **Una ventaja de cálculo que no basta.** I12 e I13 miden la utilidad del aprendizaje automático, y ninguno de los dos se cumple. El modelo calcula muy rápido (I14), pero no se acerca lo suficiente al mejor plan encontrado.
- **No se corrige nada después de abrir.** La prueba ya está abierta, así que estos «No» se informan tal cual, como pide la tesis cuando la meta no se alcanza. Cualquier mejora del modelo exigiría escenarios y semillas de prueba nuevos.

## 5. Conclusión para la tesis (con datos sintéticos)

1. **Frente al programa actual del cruce,** el clasificador de planes reduce la demora un 26,6 % (I11), con un intervalo que no toca cero. La ventaja típica es de unos 9 s/veh por familia, y es mayor cuando el plan vigente se satura. Todos sus planes cumplen las restricciones (I10).
2. **Frente a la mediana,** no hay diferencia demostrable en conjunto. El modelo solo aporta en la demanda P4 alta, donde gana de 4 a 8 s/veh.
3. **El modelo queda un 6,9 % por detrás del mejor plan encontrado (I12),** y su ciclo difiere en 11,3 s en promedio (I13). Las dos metas no se cumplen. La brecha está en P3 alta y en P4 desde el 50 %.
4. **El modelo responde unas 4 900 veces más rápido que la búsqueda (I14).**
5. **Webster no sirve de referencia en este cruce con estas demandas,** porque da ciclos más cortos que los permitidos. Por eso I15 solo se evalúa frente al plan vigente: allí colas y detenciones bajan.

## 6. Lo que queda

- Todo vale solo para datos sintéticos. El cierre definitivo de DEV24 y DEV25 sigue esperando la calibración y los datos reales.
- La prueba se corrió una sola vez (E5) y no se repite.
- El tiempo de la búsqueda no se registra al etiquetar, por eso I14 queda estimado. Registrarlo es una mejora pendiente para la prueba con datos reales.
- Falta decidir cómo se presenta la parte de I15 que compara con Webster, si Webster no es aplicable (antes iba a revisarlo un especialista, DEC08).
- La base vigente es 1.6.0-candidato. Siguen guardadas tres copias anteriores, que no se borran sin el OK del PO:
  - `semaforo_anterior_20261201164133`;
  - `semaforo_anterior_20261130203046`;
  - `semaforo_anterior_20261127014017`.

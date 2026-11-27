Escrito para: el Product Owner, que debe decidir cómo seguir con el hallazgo H1, y el asesor, que congelará con esta información el protocolo del experimento principal.

# Acta 2026-11-27: H1 · F0 (ruido de la etiqueta y qué hacer)

- **Orden del PO (2026-11-27):** «empieza por el 1 y el 2». El punto 1 era estudiar el ruido de la etiqueta para congelar el protocolo con cifras.
- **Versión consolidada.** Reemplaza las tres versiones anteriores del mismo día (commits `fa1e9c5`, `7c63ec2` y `71917d6`), que tenían errores. Esos errores se explican en la sección 6.
- **Qué se hizo:** un análisis de solo lectura. **No se simuló nada.** Se usaron:
  - las 112 búsquedas de DEV24, cuyas trazas guardan la demora de cada plan en cada semilla;
  - la selección de DEV25, con las demoras semilla por semilla de la mediana, XGBoost y el plan actual en los 21 escenarios de validación.
- **Código:** `scripts/ruido_etiquetas.py` (commit `aedf9bb`).
- **Resultado:** `datos/evidencia/h1-ruido/dev24-provisional-por-nivel.json`.
- **Datos:** sintéticos, con los autos sin calibrar. **La prueba no se usa.**

## 1. Lo que se comprobó antes de comparar

| Comprobación | Resultado |
|---|---|
| ¿La etiqueta y los planes de DEV25 se midieron con las mismas semillas? | **Sí.** Los finalistas usan las semillas 2001 a 2013, y la selección de DEV25 también (D17 de DEV16). Se compara semilla por semilla |
| ¿Con las mismas reglas de medición? | Sí. Es la misma versión de reglas (`e2ab7def…`), y las semillas incompletas cuentan con su cota inferior en los dos casos |
| ¿Qué colapsos se admiten en la etiqueta? | Ninguno en la búsqueda (3 semillas) y hasta 3 de 13 entre los finalistas (`selection-1.2.0`). La mediana cumple ese límite en 19 de los 21 escenarios. No lo cumple en P3-N055-V02 (6 de 13) ni en P3-N075-V01 (4 de 13) |
| ¿Qué planes se prueban en cada escenario? | **Los mismos 41 en los 112 escenarios:** el plan actual y 40 sorteados una sola vez. De esos 41, solo **16** terminaron siendo etiqueta de algún escenario. El plan de la mediana no está entre ellos: queda a 12 s, en algún tramo verde, del candidato más cercano |
| ¿Hay algo sin comprobar? | No se pudo repetir una misma simulación en DEV24 y en DEV25 para confirmar que dan idéntico resultado. El plan actual solo se simuló en la búsqueda, con otras semillas. Se da por comparable por las tres filas anteriores |

## 2. Hallazgo principal: hay dos regímenes de demanda

La demanda se expresa en porcentaje de la demanda total del escenario sintético base (ESC-SINT-001). Cada nivel tiene 8 escenarios.

| Nivel | Variación entre semillas de un mismo plan (mediana) | Error de la diferencia entre los dos mejores finalistas | Sin etiqueta |
|---|---|---|---|
| 35 % a 70 % | **0,6 a 2,4 s/veh** | 0,2 a 2,3 s | 0 |
| 75 % a 100 % | **21 a 63 s/veh** | 5,5 a 28 s | 3 |

- **Hasta el 70 %,** una simulación casi no cambia de una semilla a otra. Con 13 semillas, los planes se comparan con precisión.
- **Hasta el 70 % hay excepciones.** En los niveles 40 % y 65 %, algunos escenarios tienen semillas con colapso, y ahí 13 semillas no bastan.
- **Desde el 75 %,** algunas semillas colapsan y otras no, y la demora salta mucho. **Con 13 semillas no se puede saber qué plan es mejor.**
  - En 23 de los 48 escenarios, el ganador entre finalistas cambia en más del 20 % de los remuestreos de semillas.
  - Llevar el error a 2 s pediría de 128 a más de 2 500 semillas por plan, según el nivel.
- **El corte entre 70 % y 75 % se vio en los datos, no se fijó antes.** Para el protocolo hay que definirlo con un criterio medible y fijado de antemano, por ejemplo la proporción de semillas que colapsan con el plan actual.

Las cifras de la versión anterior («13,5 s de variación», «1,0 s de error») eran medianas de los dos regímenes mezclados. No describían a ninguno.

## 3. Qué pasa en cada régimen (21 escenarios de validación de DEV25)

| | Etiqueta | XGBoost | Mediana | Plan actual |
|---|---|---|---|---|
| **35 % a 70 %** (10 escenarios, 5 familias) | **39,7** | **42,3** | 47,3 | 55,4 |
| **75 % a 100 %** (11 escenarios, 6 familias) | 75,7 | 95,1 | 71,4 | 117,8 |

Demora media en s/veh, con las semillas 2001 a 2013.

- **Hasta el 70 %, el estimador funciona.**
  - XGBoost le gana a la mediana por **5,0 s/veh** y es mejor en **9 de los 10** escenarios.
  - Queda a 2,6 s de la etiqueta, que es lo mejor que se encontró.
  - La etiqueta supera a la mediana en 6 escenarios, con diferencias mayores que su error. Hay 3 empates y 1 en que gana la mediana.
- **Desde el 75 %, nada se puede distinguir.** Frente a la etiqueta, la mediana y XGBoost empatan en 9 de los 11 escenarios, porque la diferencia es menor que su error. Aun así, XGBoost propone planes que colapsan más: pierde contra la mediana por 23,8 s/veh en promedio y gana solo en 2 de 11.
- **El resultado global de DEV25** (mediana 59,9 contra XGBoost 70,0) **lo decide el régimen de 75 % o más.** Ese resultado sigue en pie, porque las reglas se fijaron antes de verlo y no se cambian ahora. Pero la conclusión «XGBoost no supera a la mediana» es incompleta: hasta el 70 % sí la supera.

**Límites de esta lectura:**
- La separación por régimen se hizo después de ver los resultados.
- Son 5 y 6 familias por régimen.
- Los datos son sintéticos y sin calibrar.
- **Es un indicio para diseñar el protocolo, no una conclusión de la tesis.**

## 4. Otros hechos que sirven para el protocolo

- **La etiqueta casi no sigue a la demanda.** Entre el 35 % y el 70 %, el ciclo de la etiqueta va de 121 a 202 s, sin tendencia clara. Dos variantes de la misma familia difieren en 4,3 s por tramo verde, igual en los dos regímenes.
- **La causa probable:** la etiqueta siempre es uno de los mismos 41 planes, y en la práctica uno de 16. Entre planes de demora casi igual, la elección salta de uno a otro. Esto **no se probó.**
- En demora casi no importa: hasta el 70 %, XGBoost queda a 2,6 s de la etiqueta. **Sí importa para el criterio de precisión** (D17, punto 4), que compara los verdes con la etiqueta.
- **Desde el 75 %, la búsqueda deja menos planes elegibles:** de 3 a 28 de los 41 (mediana 18), contra una mediana de 30 hasta el 70 %. Es porque la búsqueda no admite colapsos.

## 5. Opciones y recomendación

| # | Opción | Juicio con las cifras verificadas |
|---|---|---|
| A | Aceptar la mediana para todo | Desperdicia la ventaja que XGBoost muestra hasta el 70 % |
| B | Más semillas de finalistas | **No sirve.** Desde el 75 %, llevar el error a 2 s pediría más de cien semillas por plan. Hasta el 70 %, casi siempre basta con 13 |
| C | Etiqueta suavizada (promedio de finalistas empatados) | **No ahora.** Hasta el 70 %, la ganancia posible es de 2,6 s como mucho. Desde el 75 %, promedia planes que no se distinguen. Además, el documento 01 pide que la etiqueta sea un plan encontrado y medido |
| D | Más finalistas y más semillas de búsqueda (+65 % de costo) | No ataca el problema del 75 % o más |
| E | Que el modelo aprenda la demora de cada plan | Cambia el diseño. No ahora |
| **F** | **Tratar aparte la demanda alta, en el protocolo** | **Recomendada.** Ataca el único régimen donde el método falla |

**Recomendación:**

1. **No simular nada ahora.** Ninguna de las pruebas propuestas antes, ni la C ni el refinado de la búsqueda, daría una respuesta clara:
   - desde el 75 %, el ruido entre semillas tapa cualquier diferencia;
   - hasta el 70 %, queda poco por ganar.
2. **Llevar al asesor la opción F para congelar el protocolo.** El documento 03 ya lo pide: «la regla debe revisarse con el investigador y el asesor para demanda saturada». Tres decisiones:
   - **F1. Cómo se reconoce la demanda alta:** un criterio medible y fijado antes, por ejemplo la proporción de semillas que colapsan con el plan actual.
   - **F2. Qué se hace con ella**, eligiendo una de tres:
     - (a) dejarla fuera del alcance del estimador e informarla aparte;
     - (b) ordenar los planes primero por cuántas semillas colapsan y después por demora;
     - (c) que el estimador proponga ahí un plan prudente fijo.
   - **F3. Evaluación separada por régimen**, declarada en el protocolo antes de ver la prueba. Así, unos pocos escenarios saturados no deciden todo el resultado.
3. **Mejora secundaria, para cuando se diseñe la búsqueda principal:** que cada escenario tenga planes candidatos propios o un refinado alrededor del mejor, en vez de los mismos 41 para todos. Su costo se estimaría en un F0 aparte.
4. **Pregunta clave para la tesis:** ¿en qué régimen cae el cruce real en hora punta? Depende de los conteos (DEV22) y de la calibración. Si cae en 75 % o más, el caso principal está en la zona difícil, y F2 es la decisión más importante.

## 6. Qué se corrigió frente a las versiones anteriores

| Versión | Afirmación | Por qué estaba mal |
|---|---|---|
| 1.ª (`fa1e9c5`) | «13 semillas bastan; el problema no es de semillas» | Es cierto hasta el 70 % y falso desde el 75 %. Eran medianas de dos regímenes mezclados |
| 1.ª | Recomendaba la opción C | No se había medido cuánto podía ganar ni en qué régimen |
| 2.ª (`7c63ec2`) | «Ningún modelo puede ganarle a la mediana» | Un modelo puede proponer planes mejores que la etiqueta. Y la diferencia global de 1,3 s tenía un error de ±2,8 s por las semillas |
| 2.ª | «En 5 escenarios de demanda alta la mediana gana por 11 a 39 s» | Se comparó sin medir el error. Con el error pareado, son empates salvo 1 a favor de la mediana y 1 a favor de la etiqueta |
| 3.ª (`71917d6`) | Refinar la búsqueda en escenarios de demanda alta, cerca de 1 hora | Con un error de 14 s por escenario, la prueba no podría mostrar nada |

**La lección:** comparar siempre con el error de la diferencia y separar por régimen antes de sacar conclusiones. El script ahora hace las dos cosas.

## 7. Lo que necesito del PO

1. ¿Llevamos la opción F (F1, F2 y F3) al asesor, como insumo para congelar el protocolo?
2. Mientras tanto, ¿confirmas que no se simula nada más para H1?

## 8. Continúa en H2

El diagnóstico del tráfico alto sigue en `2026-11-27-h2-f0-trafico-alto.md`. Buena parte de los colapsos viene de defectos de la red y del semáforo del caso (tramos de 0,2 a 0,7 m, giro sin ámbar), no del método. La opción F de la sección 5 queda en pausa hasta probar los arreglos de H2. «Primero colapsos y luego demora», F2 (b), queda descartada: da el mismo ganador solo el 44 % de las veces con dos mitades de semillas.

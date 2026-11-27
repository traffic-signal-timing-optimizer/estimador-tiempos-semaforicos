Escrito para: el Product Owner, que debe elegir cómo seguir con el hallazgo H1, y el asesor, que congelará el protocolo del experimento principal con esta información.

# Acta 2026-11-27: H1 · F0 (cuánto ruido tiene la etiqueta y qué hacer)

- **Orden del PO (2026-11-27):** «empieza por el 1 y el 2». El punto 1 era estudiar el ruido de la etiqueta para poder congelar el protocolo con cifras.
- **Qué se hizo:** un análisis de solo lectura de las 112 búsquedas de DEV24. **No se simuló nada.** Las trazas ya guardan la demora de cada plan en cada semilla.
- **Código:** `scripts/ruido_etiquetas.py` (commit `a22ad08`). **Resultado:** `datos/evidencia/h1-ruido/dev24-provisional.json`.
- **Datos:** sintéticos, con los autos sin calibrar. Se usan la búsqueda y los finalistas de los 112 escenarios. No se usa ningún resultado de un modelo sobre la prueba.

## 1. Recordatorio: cómo se elige la etiqueta hoy

1. Se sortean 40 planes y se agrega el plan actual.
2. Cada uno se simula con 3 semillas (búsqueda).
3. Los 3 mejores se repiten con 13 semillas nuevas (finalistas).
4. La etiqueta es el finalista con menor demora media. Si dos quedan a menos de 2 s, gana el de menos cola.

## 2. Lo que muestran los datos

| Pregunta | Resultado | Lectura |
|---|---|---|
| ¿Cuánto cambia la demora de un mismo plan de una semilla a otra? | **13,5 s/veh** (mediana de la desviación) | Mucho. Una sola simulación dice poco |
| ¿Cuánto le saca el ganador al segundo finalista? | **4,0 s/veh** de mediana | Poco |
| ¿Con qué error se mide esa diferencia con 13 semillas? | **1,0 s/veh** de mediana | Las 13 semillas bastan para medirla |
| ¿En cuántos escenarios la ventaja es menor que dos veces su error? | **49 de 102** con dos finalistas elegibles | En casi la mitad, el ganador y el segundo están prácticamente empatados |
| Si se sortean de nuevo las 13 semillas, ¿sigue ganando el mismo? | Mediana **99 %**, pero en **35 de 112** escenarios menos del 80 % | La mayoría es estable; un tercio, no |
| ¿El primero de la búsqueda (3 semillas) termina ganando? | **66 de 112** (59 %) | La búsqueda con 3 semillas ordena mal a los mejores |
| **Dos variantes de la misma familia** (casi la misma demanda, ±5 %): ¿cuánto difieren sus etiquetas? | **4,3 s** por tramo verde, en promedio | — |
| Dos familias vecinas (5 % más de demanda): ¿cuánto difieren? | **4,2 s** por tramo verde | **Igual que dentro de una familia** |
| ¿Cuántas semillas de finalistas harían falta para 1 s de error? | **14** (hoy hay 13) | Más semillas en los finalistas casi no ayudan |

## 3. Conclusión

**El problema no es que falten semillas al medir a los finalistas.** Con 13 semillas, la diferencia entre dos planes se mide con 1 s de error.

El problema es que **muchos planes distintos dan casi la misma demora**. El "terreno" de los planes es casi plano cerca del mejor. Entonces:

- La etiqueta cae en un punto bastante arbitrario de esa zona plana.
- Dos demandas casi iguales reciben etiquetas tan distintas como dos demandas diferentes.
- La etiqueta **casi no sigue a la demanda**. Por eso XGBoost no puede aprender más que la mediana (H1).
- Además, la búsqueda con 3 semillas elige a los 3 finalistas con ruido. A veces el mejor plan ni siquiera llega a finalista.

**Una buena noticia:** si el terreno es plano, un plan fijo bien elegido, como el de la mediana, ya queda cerca del mejor posible. Eso explica que la mediana le gane al plan actual por 28 s/veh.

## 4. Opciones

| # | Opción | Qué cambia | Costo | Riesgo |
|---|---|---|---|---|
| A | **Aceptar la mediana** como estimador del caso | Nada. La tesis informa H1 como hallazgo | 0 | La tesis queda con un estimador que no se adapta a la demanda |
| B | **Más semillas de finalistas** (por ejemplo 20) | Protocolo | +7 corridas × 3 finalistas = +21 por escenario (+13 %) | Casi no ayuda: el error ya es de 1 s |
| C | **Etiqueta suavizada:** en vez del ganador, el promedio de los verdes de los finalistas empatados con él (dentro de 2 s o de dos veces su error) | Regla de etiqueta. **Se prueba con los datos que ya hay** | Minutos para recalcular y entrenar, más unas 819 simulaciones (unos 40 min) para comparar en SUMO con la validación | Hay que fijar la regla antes de mirar resultados, para no ajustarla a mano |
| D | **Más finalistas** (5 en vez de 3) **y más semillas de búsqueda** (5 en vez de 3) | Protocolo | De 162 a unas 270 corridas por escenario (+65 %). Para 112 escenarios, de 14–18 h a 24–30 h | Más costo; solo vale si C muestra que suavizar ayuda |
| E | Cambiar lo que aprende el modelo: la demora de cada plan en vez del mejor plan | Diseño del estimador | Semanas | Cambia la tesis; no lo recomiendo ahora |

## 5. Recomendación

1. **Probar C ahora, sin simular etiquetas nuevas.**
   - Fijar la regla de suavizado por escrito antes de mirar resultados.
   - Recalcular las etiquetas de entrenamiento y validación de DEV24, reentrenar la mediana y XGBoost, y compararlos en SUMO con la validación, como en DEV25.
   - **La prueba no se toca.**
2. **Si C hace que XGBoost le gane a la mediana**, proponer al asesor el protocolo final con C y con D, ya calibrado. Así se congela con cifras.
3. **Si C no ayuda,** quedarse con A y con el protocolo actual, que ya mide bien a los finalistas. La tesis informa H1 con estas cifras.

**Costo total de probar C:** unas 1 a 2 horas, la mayor parte en las 819 simulaciones de la comparación en SUMO. Nada se borra, la base no se toca hasta la próxima carga y todo queda rotulado como **exploración de desarrollo**.

## 6. Lo que necesito del PO

- ~~¿Apruebas probar la opción C, con la regla de suavizado fijada antes de mirar resultados?~~ Reemplazado por la sección 7.
- ~~¿Quieres que la regla exacta la escriba yo, o que te la presente antes de ejecutar?~~

## 7. Revisión antes de aprobar (2026-11-27, a pedido del PO)

El PO pidió revisar las recomendaciones. Se encontraron tres problemas que **cambian la recomendación.**

### 7.1 Techo: aunque el modelo acertara la etiqueta siempre, no le ganaría a la mediana

- En la selección de DEV25, la mediana se simuló con las semillas 2001 a 2013 (D19). **Son las mismas semillas con que se midió a los finalistas.** Por eso se puede comparar directo la demora de la etiqueta con la de la mediana en los 21 escenarios de validación.
- **Demora media de la etiqueta: 58,6 s/veh. Mediana: 59,9. XGBoost: 70,0.**
- Un modelo perfecto, que propusiera siempre la etiqueta, ganaría por **1,3 s**. La regla de selección (D17 de DEV16) pide **más de 2 s**. **Ningún modelo puede ganarle a la mediana con estas etiquetas,** con o sin suavizado.
- Esa cifra es incluso optimista: el ganador se eligió con esas mismas semillas.

### 7.2 En demanda alta, la mediana es mejor que la etiqueta

En 7 de los 21 escenarios, el plan fijo de la mediana demora menos que el «mejor plan encontrado» por la búsqueda:

| Escenario | Etiqueta | Mediana |
|---|---|---|
| P1-N100-V02 | 110,4 | **71,3** |
| P1-N100-V01 | 86,4 | **54,3** |
| P2-N095-V02 | 129,6 | **105,5** |
| P1-N095-V01 | 97,1 | **76,1** |
| P1-N095-V02 | 73,8 | **62,8** |
| P3-N075-V01 | 60,9 | **54,6** |
| P3-N045-V02 | 39,3 | **37,4** |

- La búsqueda sí probó ciclos largos: 28 de los 41 candidatos tienen 180 s o más.
- **Lo que falla es la búsqueda:** 40 planes al azar, ordenados con 3 semillas, no encuentran el mejor plan cuando la demanda es alta.
- El problema no es solo el ruido entre finalistas, que es lo único que corrige la opción C.

### 7.3 La opción C choca con el diseño

- El documento 01 dice: «la etiqueta contiene el **mejor plan encontrado**, … métricas y regla de selección». Un promedio de verdes es un plan que **nunca se simuló** y no tiene métricas.
- Para usarla habría que simular ese plan promedio y cambiar el diseño, con el asesor.
- **Además, el nombre confunde:** «opción C» se parece a la «regla C» de DEC06, que es otra cosa.

### 7.4 Recomendación corregida

1. **No probar la opción C.** Por 7.1, su resultado ya se sabe: no puede pasar la regla de los 2 s.
2. **El cuello de botella es la búsqueda de etiquetas.** La propuesta para el asesor, al congelar el protocolo, es una búsqueda mejor:
   - **(F1)** refinar alrededor del mejor plan, probando planes vecinos;
   - **(F2)** pasar a finalistas a más de 3 planes (la opción D);
   - **(F3)** comprobar en la validación que la etiqueta no pierda contra la mediana.
   - Costo y diseño exactos en un F0 aparte, si el PO lo aprueba.
3. **Prueba barata antes de decidir (unos 30 min de SUMO, solo con escenarios de desarrollo):** refinar la búsqueda en los 7 escenarios de 7.2 y ver si aparece un plan mejor que la mediana. Si aparece, la búsqueda era el problema. Si no, la mediana ya está cerca del óptimo y conviene la opción A.
4. **Las cifras son sintéticas y sin calibrar.** Lo que se decida se vuelve a medir con los autos calibrados.

### 7.5 Segunda revisión (2026-11-27): correcciones a 7.1–7.4

- **Comprobado:** la selección de DEV25 usó las semillas 2001 a 2013 y contó las semillas incompletas con su cota inferior. Es lo mismo que en los finalistas (D17 de DEV16), así que la comparación de 7.1 vale.
- **7.1 decía demasiado.** «Ningún modelo puede ganarle a la mediana» es falso. Lo correcto: **un modelo que copie las etiquetas no puede ganarle por más de 2 s.** Un modelo puede proponer planes distintos de la etiqueta y mejores que ella; la propia mediana lo hace, y D17 lo dice: «un plan puede alejarse de la etiqueta y funcionar igual de bien».
- **Sobre la opción C:** 7.1 no prueba que falle. Igual no se recomienda, por 7.3 y porque solo promedia los 3 finalistas. En demanda alta, esos finalistas son peores que la mediana.
- **7.2 mezclaba casos.** De los 7 escenarios:
  - **5 son de demanda alta** (95 % y 100 %). Ahí la mediana gana por 11 a 39 s.
  - P3-N075-V01 es de demanda media.
  - P3-N045-V02 es de demanda baja. Su diferencia, 1,9 s, es menor que el epsilon de 2 s: **es un empate, no cuenta.**
  - En los 7 escenarios de demanda alta de la validación, la mediana gana en 5.
- **La prueba propuesta en 7.4 (3) estaba mal diseñada:**
  - Usaba escenarios de **validación**. Ajustar la búsqueda con ellos contamina la validación, que después elige el modelo.
  - Elegía los 7 donde la etiqueta salió peor. Ahí cualquier repetición «mejora» un poco solo por azar.
  - Las semillas: confirmar con las mismas 2001 a 2013 repite el sesgo del ganador. Las 3001 a 3013 están reservadas para la evaluación final.
  - **Diseño corregido:**
    - escenarios de **entrenamiento** con demanda de 95 % o más, elegidos por esa regla y no por cómo les fue;
    - **reglas de vecindad fijadas por escrito antes de correr;**
    - confirmación del refinado, de la etiqueta y de la mediana con semillas nuevas (4001 a 4013).
  - **Costo corregido:**
    - unas 100 simulaciones por escenario, es decir **cerca de 1 hora** para unos 12 escenarios;
    - más el código del refinado, que se guarda en git **antes** de producir datos;
    - todo rotulado como exploración de desarrollo.

**Cómo se calculó 7.1 y 7.2:** las demoras de la mediana y de XGBoost vienen de la tabla del acta `2026-11-24-dev25-f0-plan-provisional.md`. Las de la etiqueta salen de `finalist_scores` de cada traza. Si el PO aprueba seguir, el cálculo se agrega a `scripts/ruido_etiquetas.py` para que quede reproducible.

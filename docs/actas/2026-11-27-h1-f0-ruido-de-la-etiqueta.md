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

- ¿Apruebas probar la opción C, con la regla de suavizado fijada antes de mirar resultados?
- ¿Quieres que la regla exacta la escriba yo, o que te la presente antes de ejecutar?

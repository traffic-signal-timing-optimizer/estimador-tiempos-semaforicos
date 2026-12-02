Escrito para: el Product Owner.

# Auditoría general del proyecto

**Fecha:** 9 de noviembre de 2026. **Versión revisada:** commit `e0976dc`, sin cambios pendientes en el código.

Esta auditoría solo revisó y probó. No se corrigió ningún archivo del proyecto; lo único nuevo es este informe y su línea en `CONTEXTO.md`.

## 1. Conclusión

**Los resultados obtenidos hasta hoy son correctos y no hay datos errados ni desfasados en la base ni en el panel.** Volví a calcular las 143 simulaciones con un programa propio, sin usar el código del proyecto, y no apareció ninguna diferencia.

**El desarrollo va en la dirección que pide la tesis, pero el objetivo todavía no está cumplido.** Se han cerrado 18 de las 32 tareas. Lo construido demuestra que el procedimiento funciona con demanda supuesta; aún no hay datos reales del cruce, ni ejemplos para entrenar, ni modelo. Eso no es un error: es lo que falta por hacer. Pero dos puntos pueden frenar el avance si no se atienden pronto (hallazgos A1 y A2).

**Encontré errores menores en la tesis y en documentos**, varios escritos por mí en el Sprint 2. Están en la sección 4 y ninguno cambia un resultado.

## 2. Qué se comprobó

| Comprobación | Cómo se hizo | Resultado |
|---|---|---|
| Las 143 simulaciones | Recálculo propio desde las salidas de SUMO: demora, cola por acceso, detenciones de cada vehículo, atascos y choques | **0 diferencias** |
| Archivos sin alterar | 2 431 huellas de las corridas y revisión completa de `datos/` | 460 carpetas íntegras, 0 alteradas |
| Base de datos | Sus 143 filas frente al recálculo, y conciliación con los archivos (2 882) | **0 diferencias** |
| Panel | Cada corrida y las cifras resumidas (por ejemplo: 97,5 a 243,6 s/veh, −26,2 s/veh, 101,6 s/veh) | **0 diferencias** |
| Repetir la simulación | Volví a correr SUMO en 5 casos, incluidos uno con atascos y uno incompleto | Viajes y trayectorias **idénticos** |
| Comparaciones justas | Misma red, misma demanda y mismas opciones en las 143 corridas | Correcto |
| Planes aplicados | Los 21 planes distintos frente a los límites del cruce | Todos dentro de los límites |
| Selección del piloto | Repetí la elección: 21 planes, 3 pasan, ningún finalista cumple | Igual a lo publicado |
| Prueba final protegida | Las semillas 3001 a 3013, reservadas para la prueba final | **Nunca se usaron** |
| Webster | Repetí a mano la fórmula del ciclo de Webster con los tres valores de saturación probados (1 500, 1 800 y 1 900 veh/h por carril) | Igual: ciclos de 189,2 / 106,6 / 95,6 s. Solo el de 1 500 supera el mínimo de 120 s y es aplicable |
| Mapa del cruce | Red frente a tu carpeta original; 23 movimientos; sentido de cada acceso | Correcto |
| Reglas de los tiempos | Verificador propio con 30 000 planes, y corrector | 0 discrepancias; todos los corregidos son válidos |
| Escenarios y partición | Generé 36 escenarios dos veces y los separé en grupos | Idénticos; ningún grupo mezclado |
| Calidad del programa | Revisión completa de estilo, tipos y 5 521 pruebas | 5 519 pasan, 1 omitida, 1 falla (la inestable); 43 de 43 contratos |
| Las pruebas detectan errores | Dañé a propósito 10 fórmulas clave en una copia | **10 de 10** detectados |
| Código reutilizable y seguro | Búsqueda de datos fijos de Frutales, contraseñas y riesgos | Sin lógica de Frutales, sin contraseñas, todas las librerías de PyPI |
| Bibliografía | Citas contra referencias, y existencia de cada DOI | 31 de 31 DOI existen |

La diferencia entre 143 y 156 que dejé pendiente en el acta de cierre ya está explicada: son 146 carpetas de simulación (143 cargadas y 3 excluidas con decisión) más 10 unidades que no son simulaciones (caso, protocolos, escenario, búsqueda, comparador y decisiones).

## 3. Avance frente a los objetivos de la tesis

Comparado contra `TB2-261-2097-11-RV-u202018143-u201523381.docx` (capítulo 1: objetivos OE1 a OE4 e indicadores I1 a I15), que es la versión de referencia desde el 9 de noviembre.

| Objetivo (TB2) | Listo | Falta | Estado |
|---|---|---|---|
| **OE1. Analizar** el proceso, la intersección, su demanda y la literatura, para fijar requerimientos y elegir técnicas | Capítulo 1 (problema y proceso actual); capítulo 2 completo (26 estudios, taxonomía y conclusiones); 15 historias de usuario con criterios; caso registrado y validado | Demanda real de la intersección: la base tiene 0 aforos. No encontré el registro de la revisión de los requerimientos por el asesor | **Mayormente cumplido** en lo documental; falta la demanda real |
| **OE2. Diseñar** la representación, los escenarios, las referencias y la arquitectura del modelo | Capítulo 3 completo: diseño conceptual, funcional y arquitectura (niveles C4 1 a 4) | Matriz que relacione cada requerimiento con su componente, y lista de verificación del diseño revisada por el asesor: no las encontré | **Casi cumplido**; faltan dos evidencias |
| **OE3. Construir** (calibrar con datos de campo, generar escenarios y referencias, entrenar y seleccionar el modelo) | Red del cruce y simulación repetible; 36 escenarios sintéticos con partición sin mezcla; búsqueda probada en un piloto; base de datos y panel | Calibración con datos reales (0 contrastes); etiquetas para entrenar; entrenamiento y selección del modelo (DEV16 sin iniciar) | **Parcial** |
| **OE4. Validar** el modelo en escenarios no usados, frente al plan vigente, Webster y la búsqueda | Reglas de factibilidad; medición de demora, cola y detenciones; plan vigente y Webster como comparadores (provisionales) | Modelo, consulta de tiempos, comparación completa y prueba final | **Parcial**, con muy poco avance en la parte de validación |

Indicadores de TB2 (Tabla 3, I1 a I15):

| Indicador | Evidencia hoy |
|---|---|
| I9 Reproducibilidad (100 %) | **Sólida** para lo construido: repetí 5 simulaciones y salieron idénticas |
| I6 Componentes críticos implementados y probados (100 %) | **En curso:** están listos caso, datos, simulación, referencias, medición, trazabilidad y base; faltan entrenamiento, estimación, consulta y paquete del modelo |
| I1 Requerimientos validados; I2 Selección de técnicas; I4 Cobertura del diseño; I5 Criterios de diseño experimental | Existen los documentos, pero **no encontré el registro de revisión** que las metas exigen (matriz con revisión, lista del asesor) |
| I3 Error de aforos por video; I7 GEH; I8 Correspondencia del desempeño | **No se pueden medir:** no hay aforos reales |
| I10 a I15 (factibilidad, reducción de demora, cercanía a la búsqueda, precisión, ahorro de cálculo, colas y detenciones) | **No se pueden medir:** no hay modelo ni prueba final |

Diferencias dentro de la propia documentación (hallazgo nuevo, nivel medio):

- En TB2, el capítulo 1 usa los objetivos Analizar, Diseñar, Construir y Validar, con indicadores I1 a I15. El capítulo 3 (Tabla 16, secciones 3.1 y 3.2) sigue con los objetivos y los indicadores de la versión anterior (OE1 a OE4 con otro significado, e I1 a I8). Por ejemplo, la reproducibilidad es I9 en la Tabla 3 e I8 en la Tabla 16.
- La matriz del repositorio (`documentacion/matrices/trazabilidad.csv`) también usa la numeración anterior. Hay que reasignar historias, objetivos e indicadores a la numeración de TB2.

**El alcance se respeta:** una intersección, secuencia fija, evaluación por simulación y resultados sin presentar como mejora real.

## 4. Hallazgos

«Alta» significa que frena un objetivo de la tesis o su entrega; «media», que conviene corregirlo antes de presentar; «baja», que es orden o limpieza.

### Alta

**A1. Los datos reales del cruce todavía no están procesados.** El proyecto está en el periodo de datos sintéticos, como estaba previsto, y los videos del cruce ya existen y se van a procesar. Hasta que se obtengan los conteos, no se pueden medir los indicadores que dependen del campo (I3, I7 e I8 de TB2), y el conjunto principal, la calibración y la prueba final quedan en espera. No es un error: es una etapa pendiente, y es el mayor riesgo para el calendario porque todo lo posterior depende de ella. Pendiente de corregir: las medidas de los tramos; la red modela 471 m de Javier Prado y se midieron 800 m. El plan de 206 s tampoco se ha contrastado en campo.

**A2. La regla aprobada para los incidentes no está en el programa.** *(Resuelto el 2026-11-09: ver `docs/actas/2026-11-09-dec06-regla-c.md`. Queda pendiente confirmar dos valores, cargar los datos nuevos a la base y congelar el protocolo.)* Aprobaste contar los incidentes aislados (regla C), pero la búsqueda sigue con la regla estricta: cualquier semilla con un atasco descarta el plan. Con esa regla el piloto no produjo ningún ejemplo para entrenar. La tesis (3.1.5) ya describe la clasificación en limpia, incidente aislado o colapso. Hay que programarla antes de DEV16.

**Por qué ningún finalista cumplió en el piloto.** Con la regla estricta, un finalista solo vale si sus 13 simulaciones salen limpias (sin teletransportes, sin choques y con todos los vehículos terminados). Revisé las 39 simulaciones de los tres finalistas:

| Finalista (ciclo) | Simulaciones con problema | Qué pasó | Con la regla C |
|---|---|---|---|
| 176 s (el de menor demora, unos 76 s/veh) | 2 de 13 | Semilla 2001: 30 teletransportes y simulación incompleta. Semilla 2009: 1 teletransporte y simulación incompleta. | Podría entrar: la 2009 sería un incidente aislado y la 2001 un colapso, que se permite como máximo 1 vez en 13. Falta confirmarlo con la regla programada. |
| 221 s | 1 de 13 | Semilla 2007: simulación incompleta, sin teletransportes ni choques. | Probablemente entraría, si los vehículos sin terminar no pasan del 1 %. |
| 143 s | 10 de 13 | Hasta 16 teletransportes por simulación y 4 choques. Terminaron todos los vehículos, pero el cruce se atascó con la mayoría de las semillas. | Seguiría descartado: los incidentes no son aislados. |

Conclusión: la regla estricta explica por qué hoy no hay referencia, y la regla C probablemente lo cambiaría. Pero la causa de fondo es la demanda supuesta que satura el cruce (M1): si los incidentes son lo normal, ya no son «aislados» y conviene revisar la demanda antes de generar el conjunto de entrenamiento.

**A3. La tesis no está lista para entregar.** Resumen, abstract y capítulo 5 siguen siendo plantilla, y quedan 98 campos `[COMPLETAR]`. De ellos, 28 son del Sprint 2 y necesitan datos del equipo: horas, reuniones, responsables. El Sprint 1 sigue escrito en futuro.

### Media

| N.º | Hallazgo | Qué hacer |
|---|---|---|
| M1 | **La demanda supuesta satura el cruce.** En el carril más cargado de Javier Prado entran cerca de 781 vehículos equivalentes por hora y con el plan actual caben unos 717. Por eso hay teletransportes (SUMO retira un vehículo atascado) en 59 de 143 corridas y choques en 15. | Revisar la demanda antes de generar el conjunto de entrenamiento |
| M2 | **Toda la variación es de conductores, no de llegadas.** Las 143 corridas usan el mismo archivo de llegadas; las semillas solo cambian el comportamiento dentro de SUMO. | No presentar esa dispersión como variación de la demanda |
| M3 | **La tesis menciona restricciones peatonales** (3.1.5, 3.1.7 y Tabla 8), pero la Tabla 7 y 3.1.2 dicen que no se modelan. | Unificar: «cuando puedan representarse» |
| M4 | **«Ninguna consulta devuelve datos de la prueba» (3.1.6) exagera.** Vale para el panel y las vistas de lectura, pero el usuario de carga de la base ve todas las tablas. | Precisar qué usuarios quedan bloqueados |
| M5 | **28 de las 91 tablas y figuras no se mencionan en el texto**, entre ellas varias del Sprint 2. | Agregar la mención |
| M6 | **Fechas del Sprint 1.** La tesis dice del 12 al 23/10, pero el primer registro es del 19/10 y sus tareas se cerraron entre el 29/10 y el 02/11. | Ajustar a lo ocurrido |
| M7 | **Errores míos en el Sprint 2.** La tarea T52 cita un commit equivocado (va `90f3b52`). El 27 de 30 de la Tabla 56 no incluye HU14. La Tabla 60 da HU15 como 5 de 5 sin decir que un control quedó parcial y dos con reserva. Las 143 corridas no se desglosan (102 + 28 + 13). | Corregir |
| M8 | **El roadmap (Tabla 16)** no menciona la base de datos ni el panel. | Agregar |
| M9 | **Dos diagramas confunden.** En AT3, P6 aparece como paso del cambio de base y en realidad solo se declara. En AS4, una flecha parece subir datos a GitHub público, y eso no ocurre. | Redibujar |
| M10 | **El último respaldo no incluye las 13 corridas más recientes.** Esas corridas sí están en los archivos originales. | Correr `bd respaldar` |

### Baja

- **Documentos desfasados:** `CONTEXTO.md` línea 450 todavía dice 130 corridas. El acta de cierre deja como pendiente la diferencia 143/156 y dice que falta renombrar el Word, que ya renombraste. El plan de DEV16 sigue listando DEC06 y DEC09 como abiertas. El registro de cambios de la tesis usa el nombre viejo del archivo.
- **DEV04** figura como hecha, pero no tiene acta de cierre.
- **Cuatro referencias no se citan** en el texto: Hunt (1982), Sims (1980), FHWA (2014) y Naciones Unidas (2019).
- **Queda una base de pruebas sobrante:** `semaforo_pruebas_33784_cc04b75f`.
- **Las 130 corridas más antiguas** no registran la versión del código con que se hicieron. El dato se agregó después; repetí varias de ellas y salen iguales.

## 5. Pendientes que acordamos dejar para después

Siguen tal como los dejaste y no frenan el avance:

- **D4:** la base sigue aceptando conexiones de toda la red (comprobado hoy).
- **Prueba inestable de reconstrucción:** falló 1 vez en la revisión completa y 1 vez en 10 repeticiones. La causa sigue sin conocerse.
- **D12:** las dos bases anteriores se conservan, como pediste.
- **Ensayo a escala:** se hace con DEV16.

## 6. Lo que esta auditoría no pudo comprobar

- **Que la simulación se parezca a la realidad.** Sin datos de campo nadie puede saberlo.
- **Las 20 000 propuestas del corrector** citadas en la tesis: no repetí esa corrida exacta; la reemplacé por mi propia prueba con 30 000.
- **Las 143 simulaciones completas:** repetí 5 en SUMO. Las demás las recalculé desde sus salidas guardadas.
- **La bibliografía por dentro:** comprobé que cada artículo existe, no lo que dice.
- **Instalar el proyecto en otra laptop**, y revisar la tesis página por página.

## 7. Orden sugerido

1. Procesar los videos para obtener los conteos reales y corregir las medidas de los tramos (A1).
2. Programar la regla C y revisar la demanda (A2 y M1), antes de DEV16.
3. Corregir la tesis (M2 a M8) cuando el equipo complete los datos que faltan (A3).
4. Hacer el respaldo y la limpieza de documentos (M10 y bajas).

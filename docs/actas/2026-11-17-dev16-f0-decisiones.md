Escrito para: el Product Owner (qué se decidió y por qué) y el equipo técnico (qué ejecutar en F1 a F5).

# Acta 2026-11-17: DEV16 · F0 (decisiones, sin código)

- **Tarea:** DEV16, entrenar la mediana y XGBoost (HU09; P0, tamaño M). Dependencias DEV12 y DEV14, cerradas.
- **Autorización:** el PO ordenó ejecutar F0 y **delegó las decisiones** («analízalas bien para que sean decisiones en beneficio del propósito»). Ninguna línea de código cambió.
- **Plan de origen:** `docs/actas/2026-11-05-plan-dev16.md`.
- **Fuentes:** el documento 01 (secciones «Búsqueda propuesta reproducible» y «Aprendizaje y selección»), el documento 02 (DEV16, HU09, DEC07), `pruebas.csv` (QA15 y QA19), ADR05, ADR06, ADR07 y ADR08, la F0 de DEV12, la regla C de DEC06, `case.json` y la etiqueta del piloto `20261109T234310Z_e63818ec`.
- **Datos:** todos sintéticos. Ningún resultado de DEV16 se presentará como observado en Lima.
- **Modelo:** Opus.

## 1. Para qué sirve DEV16 y qué no tiene que demostrar

DEV16 construye el primer predictor que aprende de ejemplos: recibe la demanda de una intersección y propone los verdes y el ciclo. Se entrenan dos predictores y se elige uno con datos de desarrollo:
- **La mediana:** el mismo plan para cualquier demanda. Es la referencia sencilla.
- **XGBoost:** un plan que cambia con la demanda.

HU09 dice: «el cierre funcional no exige ventaja científica». **DEV16 se acepta si el proceso es correcto, no si gana XGBoost.** La pregunta de la tesis (¿el modelo mejora al plan actual en el caso?) se responde en DEV26, con la prueba final y el protocolo congelado.

Aun así, el proceso tiene que darle al modelo una oportunidad justa. Si los datos no le permiten aprender nada, la comparación con la mediana no dice nada. Las decisiones de abajo buscan las dos cosas: un proceso limpio y un conjunto de datos del que se pueda aprender algo.

## 2. Lo que encontré al analizar (y que cambia el plan)

| # | Hallazgo | Por qué importa |
|---|---|---|
| H1 | **Cada escenario sortea su propio menú de planes.** La búsqueda de DEV14 arma la semilla del sorteo con el nombre del escenario (`search.py`, línea 379). Con 20 planes elegidos al azar entre 4 456 296 posibles, dos demandas casi iguales pueden recibir etiquetas muy distintas solo por suerte del sorteo | El modelo aprendería esa suerte, no la relación entre demanda y verdes. Es el mayor riesgo para la calidad de las etiquetas |
| H2 | **Cada demanda trae 115 datos:** 23 movimientos, cada uno con su flujo y la proporción de sus 4 clases de vehículo | Con 24 ejemplos de entrenamiento, 115 entradas son demasiadas para que los árboles encuentren la señal |
| H3 | El documento 01 fija el orden de selección: **factibilidad, cobertura, desempeño simulado en validación, precisión y costo** | El plan del 05/11 decía «error en validación» en tercer lugar y omitía la simulación. **Prevalece la documentación:** el candidato se elige por cómo funciona su plan en SUMO, no solo por cuánto se parece a la etiqueta |
| H4 | La partición de DEV12 asigna las familias por sorteo, sin estratos | Con pocas familias, la validación podría quedarse sin los escenarios de demanda alta, o sin un patrón de tránsito |
| H5 | Con 20 familias de 2 variantes (lo propuesto el 05/11), la validación tendría 4 familias | Dos variantes de la misma familia valen casi como una sola: el modelo vería 12 situaciones distintas, no 24 |
| H6 | DEC07 («dominio, particiones, K, B, epsilon, margen e IC») la fijan «investigador y ML con desarrollo; nunca con test» | Esta F0 es justo donde se fijan sus valores de desarrollo. Quedan **provisionales** hasta congelar el protocolo (DEV24) |

## 3. Decisiones

### A. Conjunto de desarrollo (F1)

| # | Decisión | Motivo |
|---|---|---|
| D1 | **40 familias de 1 escenario cada una**, en lugar de 20 familias de 2 variantes. El costo es el mismo: 40 escenarios | Con el mismo número de simulaciones, el modelo ve 40 situaciones distintas y no 20 (H5). La validación pasa de 4 a 8 familias. **Cambia el tamaño que el PO aprobó el 05/11 en su forma, no en su costo.** Si el PO prefiere la forma anterior, se revierte sin tocar el resto |
| D2 | **Las familias combinan 4 patrones con 10 niveles de demanda.** Patrones: P1, las proporciones de ESC-SINT-001; P2, Javier Prado de este a oeste reforzado (punta de la mañana); P3, Javier Prado de oeste a este reforzado (punta de la tarde); P4, Los Frutales reforzado. Niveles: del 55 % al 100 % de los 5 340 veh/h de ESC-SINT-001, de 5 en 5 puntos. Cada movimiento de una familia varía ±5 % alrededor de su valor central (rango de DEV11). La composición por clase es la de ESC-SINT-001 en todas (DEC07 sin aforos) | Los verdes óptimos cambian cuando cambia **qué** calle carga más, no solo **cuánto** tránsito hay. Sin esa variación, el mejor predictor posible sería un plan fijo y la comparación con la mediana estaría decidida de antemano. Los patrones siguen el orden de flujos de Frutales (Javier Prado domina; los dos sentidos se alternan entre la mañana y la tarde). Más del 100 % casi seguro da colapsos (el plan actual ya colapsa en 9 de 13 semillas al 100 %) |
| D3 | **ESC-SINT-001 queda fuera del conjunto.** Su demanda cae dentro del dominio (P1, 100 %), pero ningún ejemplo es ella | Así sirve después como consulta de demostración (DEV18 y DEV20): el modelo propone un plan para una demanda que no vio, y se compara con su etiqueta de 176 s y con el plan actual |
| D4 | **Partición de DEV12, sin cambiarla: 0,6 / 0,2 / 0,2 por familia, es decir 24 / 8 / 8.** Para evitar H4, la semilla de la partición se elige con una regla fijada ahora: se prueban las semillas 1, 2, 3… en orden y se publica la primera cuya validación y cuya prueba tengan al menos 3 de los 4 patrones y al menos un nivel de 90 % o más. Todas las semillas probadas se registran | La regla solo mira el patrón y el nivel de cada familia, que se conocen antes de simular. No mira etiquetas ni resultados, así que no hay fuga. La prueba se reserva una sola vez (DEV12, D8) |
| D5 | **El menú de planes es común a todos los escenarios.** El sorteo de candidatos usa la misma semilla para todos los escenarios del conjunto (H1). Es un cambio pequeño en la búsqueda, con una versión nueva y opcional. La búsqueda del piloto se sigue verificando con su versión actual | Si todas las demandas eligen del mismo menú, dos demandas parecidas tienden a elegir el mismo plan, y la etiqueta cambia por la demanda y no por el sorteo. Es la forma más barata de reducir el ruido de las etiquetas: cero simulaciones extra |
| D6 | **Presupuesto B = 40** planes sorteados por escenario (el piloto usó 20), más el plan actual como candidato que no consume el presupuesto. K = 3 semillas de búsqueda (1001 a 1003), 3 finalistas, Kf = 13 semillas (2001 a 2013), regla C (`selection-1.1.0`) y epsilon de 2 s, como en el piloto. Webster no participa (DEC08 pendiente) | En el piloto solo 6 de 21 planes fueron elegibles al 100 % de demanda. Con 20 planes, a demanda alta muchos escenarios se quedarían sin referencia. Duplicar B duplica las probabilidades de encontrar un plan bueno y mantiene el costo en horas, no en días |
| D7 | **Lote de prueba de 6 escenarios antes de los 40.** Son 6 familias de **entrenamiento** (ya particionadas), elegidas por su patrón y su nivel: los niveles 55 %, 80 % y 100 % de los patrones P2 y P4. No se descartan: son parte de los 40 | Mide el tiempo, la memoria, el disco y cuántos escenarios quedan sin referencia, sin gastar el lote completo. Al ser de entrenamiento, no se mira nada de validación ni de prueba |
| D8 | **Puerta después del lote.** Se sigue con los 34 restantes sin parar si se cumplen las tres condiciones: al menos 5 de los 6 tienen referencia; ningún escenario tarda más de 20 minutos; y quedan al menos 2 GB de memoria libre y 50 GB de disco. Si alguna falla, se para y se informa al PO con una propuesta. Tras los 40, si menos del 75 % de las familias de entrenamiento o de validación tienen referencia, también se para | Un conjunto en el que faltan justo las demandas altas aprendería solo lo fácil. Los escenarios sin referencia nunca se borran: quedan como `no_reference`, con su motivo y su cobertura (documento 01) |
| D9 | **Recursos.** Antes de cada lote se miden la memoria, el disco y los procesos. Se usan como máximo 4 simulaciones a la vez, y menos si la memoria libre baja de 2 GB | Las puertas anteriores fallaron por falta de memoria (menos de 1 GB libre). Es la regla del proyecto |
| D10 | **Todo a la base desde el primer día.** Tras cada lote: `bd metricas`, `bd cargar`, `bd conciliar`. Esto es también el ensayo a escala que quedó pendiente de DEV31 (unas 6 800 corridas) | Es lo que se acordó al hacer DEV31 antes de DEV16 |

**Costo estimado:** cada escenario lleva (40 + 1) × 3 + 3 × 13 = 162 simulaciones, así que 40 escenarios suman 6 480. Hay que sumar 312 de validación (D16). Con 11,4 s de media por simulación y 4 a la vez, son unas 5,5 horas; con demanda alta, hasta 8. Disco: unos 14 GB en `datos/` y unos 7 GB en la base. Hay más de 400 GB libres en D:.

### B. Qué ve el modelo y qué devuelve (F2 y F3)

| # | Decisión | Motivo |
|---|---|---|
| D11 | **Entradas.** (a) El vector completo: flujo y composición de cada movimiento, en el orden de `case.json`. (b) Un resumen calculado sin aprender nada: el flujo total que atiende cada tramo verde variable, sumando los movimientos que tienen luz verde en ese tramo según `case.json`. Los dos predictores reciben las mismas entradas. No se imputa ningún dato faltante | El resumen responde a H2: reduce 115 datos a 4, los que de verdad pesan en el reparto de verdes (la misma idea de la fórmula de Webster). Se calcula desde `case.json`, así que sirve para cualquier otro cruce. Como no se aprende de los datos, no puede filtrar información de validación (documento 01, F3) |
| D12 | **Salidas.** Un regresor por tramo verde variable del caso (hoy t1, t3, t5 y t7; el número sale de `case.json`, no del código). El ciclo se reconstruye sumando los verdes y los tramos fijos (24 s). El plan pasa después por la corrección determinista de DEV13 (ADR06) | Es lo que dicen ADR05 y su precisión 2 |
| D13 | **Mediana.** Para cada tramo, la mediana de las etiquetas de entrenamiento con referencia. No usa librerías nuevas. Se hace primero | Es la referencia sencilla de la tesis y no depende de instalar nada (ADR05, precisión 1) |

### C. Cómo se ajusta XGBoost (F3)

| # | Decisión | Motivo |
|---|---|---|
| D14 | **Configuraciones fijadas ahora: 12 en total.** Profundidad 2 o 3; 50, 150 o 300 árboles; tasa de aprendizaje 0,05; peso mínimo por hoja 2; sin submuestreo (1,0 en filas y columnas); regularización L2 de 1,0; pérdida de error absoluto. Cada una se prueba con las entradas (a) y con las (a)+(b) de D11 | Con 24 ejemplos, árboles poco profundos y pocas opciones evitan aprender de memoria. El presupuesto queda fijo antes de ver un solo resultado: no se agregan configuraciones porque una no convenció. El error absoluto es la misma medida que la precisión (D17) |
| D15 | **La configuración se elige solo con entrenamiento**, por validación cruzada en 4 bloques de 6 familias: una familia nunca está a la vez en el bloque que ajusta y en el que mide. Gana el menor error absoluto medio de los 4 tramos. Ante un empate de 0,5 s o menos, gana la más simple (menos profundidad y luego menos árboles) | Si la configuración se eligiera mirando la validación, la validación dejaría de ser una medida limpia para comparar con la mediana. Así se usa una sola vez |
| D16 | **Reproducible.** Semilla 16, un solo hilo de cálculo, en CPU. Versión exacta de XGBoost (y de lo que arrastra: numpy y scipy) fijada en `uv.lock` tras una prueba de instalación, solo desde el PyPI oficial. Modelo guardado en JSON (ADR08). Entrenar dos veces debe dar el mismo archivo, byte a byte | Con un hilo, el resultado no depende del orden de cálculo. Con estos datos, el tiempo extra es de segundos |

### D. Cómo se elige entre la mediana y XGBoost (F4)

| # | Decisión | Motivo |
|---|---|---|
| D17 | **Orden de selección (documento 01, H3):**<br>1. **Factibilidad:** el 100 % de sus planes de validación son válidos tras la corrección. Si no, el candidato queda fuera.<br>2. **Cobertura:** responde al 100 % de los escenarios de validación con referencia. Si no, queda fuera.<br>3. **Desempeño simulado:** la demora media por vehículo en SUMO, sobre los escenarios de validación con referencia y las semillas 2001 a 2013. Una semilla incompleta cuenta con su cota inferior (regla C, D2 de DEC06). Gana el que tenga **más de 2 s** de ventaja.<br>4. **Precisión** (solo si hubo empate en 3): el error absoluto medio de los verdes frente a la etiqueta. Gana con más de 1 s de ventaja.<br>5. **Costo** (solo si sigue el empate): gana la **mediana** | El desempeño en SUMO es lo que interesa a la tesis: un plan puede alejarse de la etiqueta y funcionar igual de bien. Ante la duda, gana lo simple: el modelo complejo tiene que demostrar su ventaja. El umbral de 2 s es el mismo epsilon de la regla C |
| D18 | **Se simulan tres planes por escenario de validación:** el de la mediana, el de XGBoost y el **plan actual**. El plan actual no compite; da el contexto. Son 8 escenarios × 3 planes × 13 semillas = 312 simulaciones | Responde por adelantado lo que preguntará el asesor: ¿el modelo mejora al plan actual en demandas que no vio? Cuesta unos 15 minutos |
| D19 | **Se usan las semillas de finalistas (2001 a 2013), no unas nuevas.** La comparación entre la mediana y XGBoost es pareada: misma semilla y mismo escenario. La distancia a la etiqueta se informa, pero se advierte que favorece a la etiqueta, porque esta se eligió con esas mismas semillas | Unas semillas nuevas exigirían otra etapa en el protocolo, que no se cambia mientras no se congele. Las semillas finales siguen reservadas para DEV26 |
| D20 | **Incertidumbre:** se informa un intervalo de la diferencia de demora, remuestreando familias de validación (2 000 repeticiones, semilla fija). No decide nada en DEV16 | Con 8 familias, cualquier ventaja es incierta. Mostrarlo evita presentar una diferencia pequeña como un hallazgo |
| D21 | **Todos los intentos se guardan:** cada configuración con su error por bloque, cada plan de validación con su corrección, cada simulación y la decisión con su motivo | Lo piden el documento 01 y QA19 («registro completo») |

### E. Prueba, reentrenamiento y aceptación

| # | Decisión | Motivo |
|---|---|---|
| D22 | **La prueba del conjunto queda cerrada.** Sus 8 familias se etiquetan con las demás (hace falta para DEV26), pero ningún paso de DEV16 lee sus etiquetas. Solo se usan en la prueba de QA15: se altera una etiqueta de la prueba y el modelo, sus transformaciones y la selección deben salir idénticos (mismas huellas). El acceso pasa por `development_view` de DEV12 | ADR07 y QA15 |
| D23 | **Sin reentrenamiento en DEV16.** El candidato elegido es el entrenado solo con entrenamiento, que es el que se validó. La política para el modelo del experimento principal (DEV25) queda escrita: se permite reentrenar con entrenamiento y validación juntos, **solo** con la configuración ya fijada y antes de congelar el paquete y abrir la prueba | Un modelo reentrenado no tiene una validación propia. En el piloto no aporta nada y quita claridad. La política la pide el documento 01 |
| D24 | **Solo dos candidatos:** la mediana y XGBoost. Agregar otro algoritmo exige un ADR y el acuerdo del asesor (ADR05, precisión 5). *Nota del 2026-11-29: ADR13 agrega un tercer candidato, con la aprobación del PO (acta `2026-11-29-dev25-m1-opcion-a-plan`).* | Evita elegir entre muchos modelos hasta encontrar uno que gane por casualidad |
| D25 | **DEV16 se acepta si se cumplen todas:** QA19 (medianas conocidas, registro completo, no obliga a que gane XGBoost); la mitad de QA15 que faltaba (prueba alterada sin efecto); reentrenar da el mismo archivo; la selección se repite y da lo mismo; el conjunto pasa la puerta D8; ensayos de daño detectados; la base concilia sin diferencias. **Ganar no está en la lista.** Si gana la mediana, se informa así, con sus cifras | HU09 y ADR05, precisión 4 |

## 4. Valores de DEC07 que esta F0 fija como provisionales

| Parámetro de DEC07 | Valor de desarrollo | Dónde |
|---|---|---|
| Dominio | Del 55 % al 100 % de 5 340 veh/h, en 4 patrones; composición de ESC-SINT-001 | D2 |
| Particiones | 0,6 / 0,2 / 0,2 por familia (24 / 8 / 8), con la regla de cobertura de D4 | D4 |
| K y Kf | 3 semillas de búsqueda; 3 finalistas con 13 semillas | D6 |
| B | 40, más el plan actual | D6 |
| Epsilon | 2 s, en la búsqueda y en la selección | D6, D17 |
| Margen e intervalo | En DEV16 solo se informan (D20). Los fija el protocolo antes de DEV26 | D20 |

Ninguno se congela aquí. Al congelar el protocolo (DEV24) se revisan con lo que muestre DEV16 y con la opinión del asesor.

## 5. Fases y modelos

| Fase | Contenido | Modelo | Por qué |
|---|---|---|---|
| F1 | Especificación de las 40 familias; búsqueda con menú común (versión nueva); partición con la regla de D4; lote de prueba y puerta; los 34 restantes; carga y conciliación en la base | **Opus** (el plan decía Sonnet) | Toca la búsqueda y produce las etiquetas. Si estas salen mal, todo lo demás sale mal sin que nada falle a la vista |
| F2 | Armar el conjunto de entrenamiento desde la vista de desarrollo; entradas de D11; mediana; QA19 para la mediana | Sonnet | Sin librerías nuevas, riesgo bajo |
| F3 | Instalar y fijar XGBoost; validación cruzada de las 12 configuraciones; modelo en JSON; prueba de reproducibilidad | Opus | Primera librería de aprendizaje del proyecto |
| F4 | 312 simulaciones de validación; selección con el orden de D17; intervalo de D20; cierre de QA15 y QA19 | Opus | Una selección mal hecha parece buena sin que se note |
| F5 | Seguridad, ensayos de daño, inspección contra la documentación y el caso real, acta de cierre | Sonnet (el plan decía Haiku) | La inspección de una tarea de riesgo alto necesita detectar fugas sutiles |

Cada fase espera la orden del PO, salvo que él pida ejecutarlas seguidas.

## 6. Límites que se declaran desde ahora

- **Todo es sintético.** Los patrones y niveles de D2 son un supuesto del equipo, no aforos. El modelo del caso real se entrena en DEV25, con datos de campo y el protocolo congelado.
- **La etiqueta es «el mejor plan encontrado» entre 41, no el óptimo.** D5 y D6 reducen el ruido, pero no lo eliminan.
- **24 ejemplos de entrenamiento son pocos.** Es un piloto del proceso; el corpus principal (DEV24) se dimensiona con lo que se aprenda aquí.
- **El menú común (D5) hace que el modelo aprenda a elegir dentro de ese menú.** Si el menú no contiene un buen plan para alguna demanda, ninguna etiqueta lo tendrá. Se mide con la cobertura de D8.
- **Webster** no se usa como candidato ni como comparación hasta que lo revise el especialista (DEC08).

## 7. Lo que cambió respecto del plan del 05/11

| Punto | Plan del 05/11 | Esta F0 | Motivo |
|---|---|---|---|
| Tamaño | 20 familias × 2 variantes | 40 familias × 1 | D1 (H5); mismo costo |
| Etiquetas | Búsqueda de DEV14 tal cual | Menú común y B = 40 | D5 y D6 (H1) |
| Tercer criterio de selección | Error en validación | Desempeño simulado en SUMO | H3; prevalece el documento 01 |
| Modelo de F1 y F5 | Sonnet y Haiku | Opus y Sonnet | Riesgo de las etiquetas y de las fugas |

## 8. Estado del repositorio

- Archivos de esta fase: esta acta, una línea en el plan de DEV16, DEV16 «en curso» en `docs/panel/avance.toml` y una fila en `documentacion/CONTEXTO.md`.
- Autor `crisroco`, sin línea de coautoría. Sin push.
- **Siguiente:** F1 con Opus, cuando el PO lo ordene.

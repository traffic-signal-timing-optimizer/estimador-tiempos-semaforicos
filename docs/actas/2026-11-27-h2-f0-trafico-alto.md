Escrito para: el Product Owner, que delegó buscar una solución para el tráfico alto, y el asesor, que la revisará antes de congelar el protocolo.

# Acta 2026-11-27: H2 · F0 (por qué falla el tráfico alto y cómo arreglarlo)

- **Orden del PO (2026-11-27):** «analices el caso y encuentres una solución cuando se ve con mucho tráfico. Busca opciones para poder mejorar o arreglar el problema».
- **Punto de partida:** acta H1 consolidada (`2026-11-27-h1-f0-ruido-de-la-etiqueta.md`). Desde el 75 % de la demanda, las 13 semillas no distinguen un plan de otro, porque algunas colapsan y otras no.
- **Qué se hizo:** un diagnóstico de solo lectura. **No se simuló nada.** Se usaron:
  - las 112 búsquedas de DEV24, con 18 144 semillas;
  - el registro de SUMO de 1 391 corridas con teletransporte, hasta 100 por nivel (al 35 % solo había 91);
  - la red y el programa del semáforo de una corrida de ejemplo.
- **Código:** `scripts/diagnostico_colapsos.py` (commit `a32eac3`).
- **Resultado:** `datos/evidencia/h2-trafico-alto/diagnostico-dev24-provisional.json`.
- **Datos:** sintéticos y sin calibrar. La red y el semáforo son los del caso real, caso-001.

## 1. Qué es un «colapso» y de dónde sale

Una semilla colapsa si tiene más de 1 teletransporte, más de 1 choque o más del 1 % de los autos sin terminar. SUMO «teletransporta» un auto, es decir, lo saca de la red y lo reaparece más adelante, cuando lleva 300 s sin poder moverse.

| Nivel de demanda | Semillas que colapsan | Causa del colapso |
|---|---|---|
| 35 % | **4,6 %** | **Solo teletransportes** |
| 50 % | 8,3 % | Casi solo teletransportes |
| 70 % | 16,9 % | Teletransportes; aparecen autos sin terminar |
| 85 % | 28,4 % | Teletransportes y autos sin terminar |
| 100 % | 43,7 % | Teletransportes y autos sin terminar, en partes parecidas |

- **Verificado:** los choques casi no influyen.
- **Verificado:** con 35 % de demanda casi no debería haber atascos, y aun así hay teletransportes. **Eso no es saturación del tráfico: es algo de la simulación que traba autos.**
- **Verificado:** con 85 % o más, además hay saturación real. Quedan autos dentro de la red cuando termina la simulación.

## 2. Dónde se traban los autos (verificado)

**Son siempre los mismos sitios, en todos los niveles.**

| Sitio | Qué pasa | Teletransportes de la muestra (35 % / 100 %) |
|---|---|---|
| Interior del cruce, carril `_24`: giro a la izquierda desde Javier Prado oeste a este hacia Los Frutales norte (segundo tramo) | El auto queda detenido **dentro del cruce** | 70 / 104 |
| Los Frutales, entrada desde el norte (`282567283#5`) | El auto espera ceder el paso y nunca puede | 57 / 85 |
| Interior del cruce, carril `_6`: Los Frutales de frente, de sur a norte | Detenido dentro del cruce | 50 / 93 |
| Los Frutales, entrada desde el sur (`88161175#3`) | Espera ceder el paso | 39 / 54 |
| Javier Prado antes del cruce (`279893869#3`, `#5`) | Cola que no avanza, sobre todo con demanda alta | 32 / 93 |

Los dos carriles internos que se traban van a **la misma salida**: Los Frutales hacia el norte, pasando Javier Prado (`282567282#2`).

## 3. Tres defectos de la red y del semáforo (verificado)

1. **Tramos de largo casi cero.** Las rutas pasan por 8 tramos de menos de 7,5 m. Un auto mide unos 5 m.

   | Tramo | Calle | Largo | Carriles |
   |---|---|---|---|
   | `282567279#1` | Javier Prado, salida al este | **0,2 m** | 4 |
   | `282567283#2` y `282567283#5` | Los Frutales, entrada desde el norte | **0,2 m** cada uno | 3 y 2 |
   | `88161175#2` | Los Frutales, entrada desde el sur | **0,2 m** | 2 |
   | `282567282#6` | Los Frutales, salida al norte | 0,6 m | 2 |
   | `282567282#2` | Los Frutales, salida al norte (la que se llena) | **0,7 m** | 3 |
   | `279893869#6` | Javier Prado, entrada desde el este | 3,9 m | 4 |
   | `282567282#4` | Los Frutales, salida al norte | 7,2 m | 2 |

   **Están justo en las entradas y salidas donde se traban los autos.** Estos tramos mínimos suelen salir al importar el mapa de OpenStreetMap y son una causa conocida de bloqueos en SUMO.
2. **Un giro pasa de verde a rojo sin ámbar** (señal 23): el segundo tramo del giro a la izquierda desde Javier Prado oeste a este hacia Los Frutales norte. SUMO lo avisa en cada corrida. Los autos que ya entraron a ese segundo tramo quedan atrapados dentro del cruce cuando empieza la fase de Los Frutales. Ahí compiten por la misma salida con los que van de frente por Los Frutales. **Coincide con el sitio que más se traba.**
3. **Un giro nunca recibe verde** (señal 9: de la calle `1436359637#0` a Los Frutales sur). SUMO lo avisa, pero **ninguna ruta lo usa**, así que no influye.

**Causa probable, todavía no probada:** los tramos mínimos y el giro atrapado sin ámbar hacen que los autos se bloqueen dentro del cruce. SUMO resuelve el bloqueo sacándolos de la red a los 300 s. Por eso cada semilla termina «limpia» o «colapsada», según si ocurrió un bloqueo o no. Con más tráfico pasa más seguido, y ahí está el gran ruido entre semillas.

## 4. Opciones, evaluadas con los datos que hay

| # | Opción | Qué ataca | Evidencia | Juicio |
|---|---|---|---|---|
| **S1** | **Corregir la red del caso:** unir los tramos mínimos y revisar el giro en dos tramos, con su ámbar, en una copia de la red | La causa probable | Los sitios que se traban coinciden con los defectos | **La solución de fondo.** Pero cambia la versión del caso. Hay que confirmar con el cruce real cómo es ese giro, y el escenario es del PO |
| **S2** | **Opción de SUMO `ignore-junction-blocker`:** un auto deja de esperar a otro que bloquea el cruce después de N segundos | El bloqueo dentro del cruce, sin tocar la red | Es la herramienta estándar de SUMO para estos bloqueos. Falta medir su efecto | **Probar primero.** Es general, sirve para cualquier cruce. Riesgo: podría contar choques falsos. Hoy el programa solo admite 2 opciones de SUMO, así que habría que agregar esta a la lista permitida |
| **S3** | **Más tiempo de vaciado** al final de la simulación, para que los autos terminen | Los autos «sin terminar» de la saturación real (85 % o más) | Con 100 %, 187 de 566 colapsos son solo por autos sin terminar | Probar junto con S2. Es más tiempo de cómputo con demanda alta |
| S4 | Etiqueta por **mediana de las semillas** en vez de la media | El ruido que quede | Con dos mitades de semillas, da el mismo ganador el 88 % de las veces (hoy, 53 %). **Pero elige planes que colapsan más:** 2,15 de 13 contra 1,62 | Solo si después de S1 a S3 queda ruido, y con el asesor, porque cambia el objetivo |
| S5 | Evaluar por separado el tráfico moderado y el alto, con un criterio fijado antes | La lectura del resultado | Acta H1 | **Sí, en cualquier caso.** Es para el protocolo |
| ✗ | «Primero menos colapsos y después menos demora» | — | Da el mismo ganador solo el 44 % de las veces, peor que la regla actual | **Descartada** (la había propuesto en el acta H1) |
| ✗ | Más semillas | — | Harían falta de 128 a más de 2 500 por plan | Descartada |

## 5. Plan propuesto

### F1. Prueba corta de S2 y S3, sin tocar la red (unas 4 a 6 horas en total)

- **Escenarios.** Solo de entrenamiento, elegidos por una regla fija: en los niveles 35, 55, 75, 90 y 100 %, la primera familia de entrenamiento en orden alfabético, con sus dos variantes. Son P1-N035, P4-N055, P1-N075, P1-N090 y P2-N100: **10 escenarios.** No se usa la validación ni la prueba.
- **Planes.** El plan actual y el de la mediana de DEV25. Son fijos e iguales para todos.
- **Semillas.** 6001 a 6013, nuevas: 1001–1003, 2001–2013 y 4001–4013 ya se usaron, y 3001–3013 están reservadas para la prueba final.
- **Variantes.**
  - **V0:** como hoy.
  - **V1:** con `ignore-junction-blocker` de 60 s.
  - **V2:** con el doble de vaciado.
  - **V3:** V1 y V2 juntas.
- **Cantidad.** 10 escenarios × 2 planes × 13 semillas × 4 variantes = **1 040 simulaciones**, de 1 a 1,5 h de máquina.
- **Código.**
  - Agregar `ignore-junction-blocker` a la lista de opciones de SUMO permitidas, con sus pruebas.
  - Preparar los escenarios con más vaciado.
  - Agregar la configuración del experimento.
  - Se guarda en git **antes** de simular.
- **Criterios fijados ahora, antes de ver resultados.** Una variante sirve si cumple las tres primeras:
  - **C1:** con 35 % y 55 %, los colapsos bajan a 1 % o menos (hoy, de 4,6 % a 10 %).
  - **C2:** con 75 % o más, la variación entre semillas baja **por lo menos a la mitad**.
  - **C3:** los choques no aumentan, y con 35 % y 55 % la demora media cambia menos de 5 %. El arreglo no debe alterar el tráfico normal.
  - **C4:** se informan también los autos atendidos y las colas.

### F2. Según el resultado

- **Si una variante cumple:** se propone como opción fija del protocolo, y se repite la calibración de DEV23 con ella. Después, la búsqueda definitiva de etiquetas, que igual faltaba.
- **Si ninguna cumple:** hace falta S1, corregir la red. Lo hago en una copia, con tu aprobación y con tu confirmación de cómo es el giro en el cruce real, y lo pruebo igual que en F1.

### Además, para cualquier cruce futuro

Proponer que la recepción de un caso **avise** de los tramos de menos de 7,5 m que usan las rutas y de los avisos de SUMO sobre fases sin verde o sin ámbar. Así este problema se detecta antes en otros cruces de Lima.

## 6. Qué cambia en lo que se le iba a decir al asesor

- Antes de proponerle reglas nuevas para el tráfico alto, conviene **arreglar la simulación**: buena parte del problema es un defecto de la red, no del método.
- Al asesor se le lleva el resultado de F1 (y de S1 si hace falta) y la propuesta S5, la evaluación por separado.
- El mensaje anterior queda en pausa.

## 7. Lo que necesito del PO

1. ¿Apruebas F1, la prueba de S2 y S3 con las 1 040 simulaciones y el pequeño cambio de código?
2. **Sobre el cruce real:**
   - El giro a la izquierda desde Javier Prado oeste a este hacia Los Frutales norte, ¿se hace en dos tramos, con una zona de espera en el separador?
   - ¿Ese giro tiene ámbar propio?
   - Lo necesito para S1, si hace falta.
3. Si llega a hacer falta S1, ¿me autorizas a corregir **una copia** de la red, sin tocar la original ni el repositorio del escenario?

## 9. Corrección de nombres (2026-11-27, después de F1)

En la primera versión de esta acta estaban **invertidos el norte y el sur de Los Frutales**, y la entrada `279893869#6` figuraba como «desde el oeste». Se corrigió con las coordenadas de la red y los grupos de verde del caso (`jp_oeste_este_flecha`, `frutales_norte` y `frutales_sur`):

- el giro que se traba es el de **Javier Prado oeste a este hacia Los Frutales norte**;
- `282567283#5` es la entrada **desde el norte**, `88161175#3` la entrada **desde el sur**, y `282567282#2` la salida **al norte**.

Las cifras y los identificadores de la red no cambian.

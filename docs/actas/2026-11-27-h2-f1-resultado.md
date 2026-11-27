Escrito para: el Product Owner, que aprobó la prueba corta de H2, y el asesor, que la revisará antes de congelar el protocolo.

# Acta 2026-11-27: H2 · F1 (resultado de la prueba corta)

- **Orden del PO (2026-11-27):** «apruebo la prueba corta, ejecútala».
- **Plan:** el de la sección 5 del acta `2026-11-27-h2-f0-trafico-alto.md`, sin cambios.
- **Código:** `333097f`, guardado antes de simular.
  - Se agregó la opción `ignore-junction-blocker` a la lista permitida, con sus pruebas.
  - Script: `scripts/h2_prueba_corta.py`.
  - Configuración con los criterios: `configs/experimentos/h2-f1-prueba-corta.json`.
- **Corrida:** 1 040 simulaciones en 38 minutos, **sin ninguna fallida**.
  - 10 escenarios de entrenamiento × 2 planes (el actual y la mediana de DEV25) × 13 semillas (6001 a 6013) × 4 variantes.
  - Se comprobó que la opción nueva llega a SUMO: la configuración de la corrida dice `ignore-junction-blocker value="60"`.
- **Resultado:** `datos/evidencia/h2-trafico-alto/f1/resumen.json`, con su bitácora semilla por semilla.
- **Datos:** sintéticos, sin calibrar. No se tocó la red, la validación, la prueba ni la base de datos.

## 1. Veredicto: ninguna variante cumple

| Variante | C1: colapsos con 35 % y 55 % (≤ 1 %) | C2: variación con 75 %, 90 % y 100 % frente a V0 (≤ 0,5) | C3: choques (V0: 13) | C3: cambio de demora en el tráfico normal (< 5 %) | ¿Sirve? |
|---|---|---|---|---|---|
| V0, como hoy | 20,2 % | — | 13 | — | — |
| V1, `ignore-junction-blocker` de 60 s | 11,5 % ✗ | 0,40 / 0,60 / 0,52 ✗ | **78** ✗ | −0,2 % ✓ | **No** |
| V2, el doble de vaciado | 20,2 % ✗ | 1,0 / 1,0 / 1,0 ✗ | 13 ✓ | 0,0 % ✓ | **No** |
| V3, V1 y V2 juntas | igual a V1 | igual a V1 | 78 ✗ | −0,2 % ✓ | **No** |

**Por eso, según el plan aprobado, el paso siguiente es S1: corregir una copia de la red.**

## 2. Lo que enseña la prueba

### Más vaciado no cambia nada

- **Verificado:** V2 da los mismos resultados que V0.
  - En estos 10 escenarios ya terminan todos los autos con el vaciado de hoy (900 s); se atiende el 99,6 % a 100 %.
  - Los colapsos son por autos que se traban, no por falta de tiempo al final.
- **Límite:** en DEV24, con 100 % de demanda, sí había colapsos solo por autos sin terminar, en otros escenarios. Esta prueba no los cubre.

### El ajuste de SUMO confirma dónde está el problema

| Lugar donde se traban los autos | Teletransportes V0 | Teletransportes V1 |
|---|---|---|
| **Giro a la izquierda desde Javier Prado oeste a este hacia Los Frutales norte, segundo tramo** (carril interno `_24`) | 47 | **44** |
| Los Frutales de frente, de sur a norte (carril interno `_6`) | 47 | 0 |
| Entradas de Los Frutales, esperando ceder el paso o en cola | 134 | 22 |
| Otros sitios, sobre todo las colas de Javier Prado | 171 | 6 |
| **Total** | **399** | **72** |

- **Verificado:** el ajuste quita casi todos los bloqueos (82 % menos), **menos uno: el segundo tramo del giro a la izquierda, que sigue igual.**
- **Verificado:** el programa del semáforo explica por qué ese giro queda atrapado:

  | Fases | Primer tramo del giro (señal 16) | Segundo tramo (señales 23 y 24) | Los Frutales (señales 6 y 7) |
  |---|---|---|---|
  | 0 y 1 (87 s) | verde con cesión (`g`) | **rojo** | rojo |
  | 2 (45 s) | verde | verde | rojo |
  | 3 (5 s) | **ámbar** | verde | rojo |
  | 4 (45 s) | rojo | **rojo, sin ámbar** | verde |

  - En las fases 0 y 1, los autos entran al primer tramo y esperan dentro del cruce, frente al segundo tramo en rojo.
  - Cuando el segundo tramo pasa de verde a rojo sin ámbar, los autos que ya estaban en él quedan dentro del cruce.
  - Ahí compiten con Los Frutales de frente por la misma salida, de 0,7 m.
- **Verificado:** un solo escenario explica casi todo el colapso con poco tráfico. P1-N035-V02 colapsa en 20 de sus 26 semillas en V0; su par, P1-N035-V01, en ninguna. **El nivel de demanda no decide: decide cuántos autos hacen ese giro.**
  - Por eso C1 da 20 % en V0, y no del 4,6 % al 10 % del diagnóstico: la regla fija de elección tomó justo ese escenario.

### El ajuste de SUMO crea choques falsos

- **Verificado:** con V1, los choques pasan de 13 a 78. De ellos, 53 ocurren dentro del cruce, en Javier Prado de frente, en los dos sentidos.
  - Con el ajuste, un auto entra al cruce aunque otro lo esté ocupando.
  - Esos choques no existen en la calle: son un efecto del ajuste.
- **Verificado:** en las semillas que hoy salen limpias, la demora con 35 % y 55 % cambia solo −0,2 %. **El ajuste no altera el tráfico normal**, pero cambia un problema por otro.

## 3. Qué sigue (F2)

**S1: corregir el giro en dos tramos, en una copia de la red del caso.** El plan aprobado lo pide si ninguna variante cumple. Opciones, de la menos a la más invasiva:

1. **Darle ámbar al segundo tramo** (señales 23 y 24) en la fase 4, como ya lo tiene el primero en la fase 3. Así no quedan autos dentro del cruce cuando empieza Los Frutales.
2. **Unir los tramos de 0,2 a 0,7 m** de las entradas y salidas, sobre todo la salida que se llena (`282567282#2`).
3. **Si en el cruce real el giro se hace de una sola vez,** quitar la espera intermedia en la red.

Antes de hacerlo necesito tus respuestas a las preguntas 2 y 3 del acta F0. La prueba de S1 sería igual a F1: los mismos escenarios, planes y semillas, y los mismos criterios C1 a C4. Son 520 simulaciones (V0 sobre la red corregida y la versión con el ajuste de SUMO), unos 20 minutos de máquina.

**V1 no se adopta.** Sus choques falsos romperían el criterio de choques de la etiqueta.

## 4. Lo que necesito del PO

1. **Sobre el cruce real**, el giro a la izquierda desde Javier Prado oeste a este hacia Los Frutales norte:
   - ¿Se hace en dos tramos, con espera en el separador, o de una sola vez?
   - ¿El segundo tramo tiene ámbar?
2. **¿Me autorizas a corregir una copia de la red y del programa del semáforo** para S1? No toco la original ni el repositorio del escenario.

## 5. Continúa

- El PO respondió (2026-11-27): en el cruce real, un solo ámbar sirve a Javier Prado oeste a este, de frente y en el giro, y después todo pasa a rojo. Autorizó la copia con ese ámbar.
- Resultado: `2026-11-27-h2-f1b-ambar.md`.
- Los nombres de norte y sur de Los Frutales se corrigieron (ver la sección 9 del acta F0).

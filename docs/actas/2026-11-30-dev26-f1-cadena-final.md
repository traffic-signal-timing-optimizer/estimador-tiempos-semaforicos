Escrito para: el Product Owner y el equipo técnico. Explica por qué se detuvo la preparación de la prueba final, qué faltaba y cómo quedó arreglado y ensayado.

# Acta 2026-11-30: DEV26 · F1 (la cadena de la prueba final)

- **Decidió el PO (2026-11-30):** «Congelar con hito». El archivo del protocolo no se toca: el congelamiento queda como un hito con fecha, huella y acta, en la base y en git.
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **La prueba final sigue cerrada.** Nada de lo de esta acta miró resultados de los escenarios de prueba. El ensayo usó un caso de juguete con su propia base temporal.

## 1. Lo que detuvo el paso 2 de DEV26

- **Lo planificado:** congelar el protocolo `CASO001_DEV24_M1` cambiando su estado de borrador a congelado dentro del archivo.
- **Por qué no se podía:** ese cambio altera la huella del archivo (`a5fa1a8b…`). Las 19 912 métricas de M1 citan esa huella, y la base rechaza el mismo protocolo con otra huella (B9; acta DEV31 F1, punto 3). Quedaba inválida toda la cadena.
- **Opciones que se presentaron:**
  - congelar con hito (elegida);
  - dejar el orden solo en git, sin la base;
  - rehacer M1 con el protocolo congelado desde el inicio (más de 60 h de máquina).

## 2. Lo que faltaba en la cadena final

Ningún paso de la prueba final se había recorrido de punta a punta. Al revisarlo aparecieron siete huecos. Todos se arreglaron dentro de lo aprobado (E1 a E6), sin cambiar ninguna decisión.

| # | Hueco | Arreglo |
|---|---|---|
| 1 | La base solo aceptaba congelar un protocolo publicado como congelado | El hito `protocol_frozen` exige la huella del archivo cargado, aunque sea un borrador (`02_reglas.sql`). `bd hito` comprueba además que, leído como congelado, el protocolo cumple el contrato: un protocolo principal no se congela con criterios sin resolver |
| 2 | `evaluate run` final exigía el estado «congelado» dentro del archivo | Ahora exige los tres hitos publicados: protocolo con la huella de su archivo, partición, y paquete del modelo con la huella del paquete (`check_frozen`) |
| 3 | La base solo aceptaba congelar el modelo que ganó la selección, no su paquete, que es el que se usa | El hito `model_frozen` y la apertura aceptan el paquete del mismo entrenamiento que ganó |
| 4 | La comparación no admitía la mediana como alternativa aparte (E2 y E4 la piden) | `bundles` admite `median`, y los pares pueden incluirla |
| 5 | La carga marcaba todas las corridas de una comparación como «desarrollo». Una corrida final se habría rechazado, porque sus escenarios son de prueba | Las corridas de una comparación final van a la etapa `final` |
| 6 | El control de semillas rechazaba las semillas finales también en la prueba final | En una comparación final, las semillas deben ser exactamente las de la etapa final del protocolo (3001 a 3013) |
| 7 | La selección del modelo buscaba la red con un nombre fijo (`osm.net.xml.gz`). Fallaba en cualquier otro cruce | Usa la red que declara el caso. Para Frutales no cambia nada: su red tiene ese nombre |

Además, la carga de un experimento final llena la partición y la selección del modelo. La tabla ya lo exigía con la regla `final_completo`, pero la carga no lo hacía.

## 3. El orden, tal como queda

1. **Congelar:** hitos de protocolo, partición y paquete del modelo, con su acta en git.
2. **Correr** la prueba final (`evaluate run`, tipo `final`). No corre sin los tres hitos.
3. **Cargar** sus métricas y su comparación. En la base quedan ocultas para la lectura y el panel.
4. **Abrir** (hito `test_opened`): recién entonces se ven los indicadores.

**Cambio frente al acta de F0:** decía «abrir la prueba y ejecutarla». La apertura de la base necesita el experimento ya cargado, porque se abre ese experimento. Por eso se abre después de correr. Lo que asegura que la prueba no se miró antes son los congelamientos: van primero, con fecha y huella.

## 4. Ensayo de la cadena completa

- **Prueba:** `tests/e2e/test_dev26_cadena_final.py`, con SUMO real y una base temporal. Tomó 2 min 46 s.
- **Datos:** caso de juguete con 9 familias, 18 escenarios, búsqueda de todos, mediana y XGBoost, selección en SUMO y paquetes.
- **Lo que comprueba:**
  - sin hitos, la prueba final no corre;
  - el protocolo en borrador se congela por hito y su archivo no cambia;
  - con los tres hitos, la prueba corre solo en escenarios de prueba y con las semillas finales;
  - la carga deja sus corridas en la etapa `final`, y el experimento con su partición, su paquete y su selección;
  - antes de la apertura, la lectura ve 0 indicadores; después, los ve;
  - un segundo congelamiento del mismo protocolo se rechaza.
- **Pruebas nuevas o cambiadas:**
  - unitarias de semillas finales, de la mediana como alternativa y de los tres hitos (`tests/unit/test_dev20_*.py`);
  - reglas de la base: borrador congelado solo con su huella, y paquete del entrenamiento ganador (`tests/integration/test_bd_reglas.py`).

## 5. Esquema 1.6.0-candidato

- **Qué cambia:** solo la regla de los hitos (`control.validar_hito`) y su descripción. Tablas y columnas, iguales.
- **Por qué hace falta reconstruir:** las reglas instaladas forman parte de las tres huellas. La base en uso (1.5.0-candidato) no aceptaría el hito del protocolo en borrador.
- **Costo:** la misma reconstrucción que el 2026-11-30, de unas 14 h de máquina. Después, el PO vuelve a aprobar tres huellas.

## 6. Lo que sigue

1. Reconstruir la base con el esquema 1.6.0-candidato. El PO aprueba las tres huellas.
2. Acta de los hitos y registro de los tres congelamientos sobre la base real.
3. Archivo del experimento final:
   - el clasificador como modelo, con la mediana y XGBoost como referencias;
   - los 22 escenarios de prueba;
   - las semillas 3001 a 3013.
4. Correr la prueba final, cargar, abrir y escribir el acta del resultado.

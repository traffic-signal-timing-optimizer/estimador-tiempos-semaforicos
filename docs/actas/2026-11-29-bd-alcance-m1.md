Escrito para: el Product Owner y el equipo técnico. Explica por qué la base nueva guarda solo la cadena M1, cómo se decide qué entra y cómo se comprobó.

# Acta 2026-11-29: alcance de la base, solo la cadena M1 (opción B)

- **Pedido del PO:** «vuelve a analizar para ver si la opción B es la mejor. Si es así, primero ejecuta el ensayo para tener una referencia», y luego «ok ejecuta opción B».
- **Cambia un principio del diseño:** B1 de ADR12. Ver la enmienda del 2026-11-29 en `docs/adr/ADR12-base-de-evidencia-postgresql.md`.
- **No se borra nada.** Los archivos de `datos/` no se tocan.

## 1. Por qué B

| | A. Todo `datos/` | B. Solo la cadena M1 |
|---|---|---|
| Corridas | 48 391 (79 GB) | 19 912 (30 GB) |
| Máquina estimada (escalada por tamaño desde la carga anterior: 26 399 corridas, 45 GB, unas 19 h + 10 h) | ~33 h + ~17 h | ~13 h + ~7 h |
| Lo anterior | En la base nueva | En sus archivos, en sus actas y en la base anterior (1.4.0-candidato), que no se borra |

**Por qué no borrar y rehacer:** borrar no se puede deshacer y las actas citan esos datos (por ejemplo, el diagnóstico H2 justifica M1). Además no acelera nada: la base se arma con lo que ya está en los archivos.

## 2. El alcance

- **Archivo:** `configs/bd/alcance.json` (`alcance-m1-v1`), con un solo protocolo: `CASO001_DEV24_M1`.
- **El resto se deduce de lo que cita cada archivo.** La regla completa está en `src/semaforo/bd/carga/alcance.py`:
  - las corridas entran si las cita una búsqueda, una selección o una comparación del protocolo;
  - los entrenamientos, si son del conjunto de aprendizaje del protocolo;
  - los paquetes, si son de esos entrenamientos;
  - el conjunto de escenarios, si lo usa ese conjunto de aprendizaje o si tiene un escenario (nombre y huella) que buscó una búsqueda del protocolo; la partición viene con su conjunto. Esta segunda vía, y la misma regla para los escenarios escritos a mano, se agregaron cuando una prueba con SUMO mostró que un protocolo con búsquedas y sin conjunto de aprendizaje quedaba sin escenarios. A M1 no le cambia nada.
- **Lo que no se puede leer queda dentro,** para que la carga diga por qué no entra.
- **Solo vale para el `datos/` de este repositorio.** Otra carpeta de datos (las pruebas, la demo del asesor) se carga completa, como antes. Esto se agregó porque la primera batería de pruebas mostró que, sin esa regla, el alcance real también filtraba los datos de prueba.
- **La prueba final (DEV26)** usa este mismo protocolo, así que su comparación y sus corridas entran solas.

## 3. Ensayos (sin tocar la base)

| Ensayo | Resultado |
|---|---|
| Lectura directa de los archivos (`datos/reportes/bd/ensayo-alcance-m1-20261129/`) | 112 búsquedas M1 con 18 144 corridas citadas, más 1 768 corridas de las dos selecciones M1: **19 912 corridas, ninguna faltante** |
| El filtro del programa (16 s) | **Dentro:** 1 caso, 1 protocolo, 1 partición, 1 conjunto de escenarios, 112 búsquedas, 19 912 corridas, 1 conjunto de aprendizaje, 3 entrenamientos, 2 selecciones y 3 paquetes. **Fuera:** 28 707 unidades (6 protocolos, 154 búsquedas, 28 478 corridas, 41 consultas, 6 comparaciones, 4 decisiones sobre corridas de DEV00 y el resto). Coincide con la lectura directa |

**Qué queda fuera:**
- las 2 080 corridas de diagnóstico del 27 de noviembre (H1 y H2);
- los comparadores de DEV15, porque su escenario no es del conjunto M1. La prueba final calcula Webster por su cuenta.

## 4. Pruebas

- **Unitarias** (`tests/unit/test_bd_alcance.py`, 8):
  - sin archivo de alcance entra todo;
  - con el protocolo entra toda la cadena;
  - con otro protocolo queda dentro solo el caso;
  - el alcance de otro repositorio no se aplica;
  - un alcance roto se rechaza;
  - lo ilegible queda dentro.
- **Con base real** (`tests/integration/test_bd_cobertura.py`, 2 nuevas):
  - lo que queda fuera no se carga, la carga registra su alcance y la conciliación da «coincide» con lo de fuera contado aparte;
  - sin el alcance, la misma base sale incompleta.

## 5. Paso que faltaba en el estimado: las métricas

- **El problema:** ninguna de las 19 912 corridas M1 tiene sus métricas publicadas (`bd metricas`), y la carga las exige. Es igual con A o con B.
- **El costo:** la vez anterior este paso tomó unas 7½ h para unas 19 000 corridas.
- **Lo que se cambió:** `bd metricas` ahora respeta el alcance, así que no mide las 2 080 corridas de diagnóstico que quedan fuera. Se corre con `--protocolo CASO001_DEV24_M1`, porque varios protocolos comparten la zona de medición.
- **Prueba nueva con SUMO:** con otro protocolo no mide ninguna corrida, y con el protocolo de los datos mide las cuatro.

## 6. Lo que sigue

1. Publicar las métricas de M1: unas 8 h.
2. Preparar la candidata con `bd reconstruir preparar`: unas 13 h.
3. Presentar las tres huellas al PO.
4. Cambiar las bases y verificar: unas 7 h.
5. Hitos y prueba final (DEV26).

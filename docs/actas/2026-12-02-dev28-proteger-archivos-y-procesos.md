Escrito para: el Product Owner (si el programa está protegido contra archivos y entradas peligrosas, y qué falta) y el equipo técnico (dónde está cada protección y qué prueba la vigila).

# Acta 2026-12-02: DEV28 · proteger archivos y procesos (acta consolidada)

- **Orden del PO:** «vamos a seguir con los pendientes técnicos» (2026-12-01, hora de Lima), con el visto bueno general para pasar de un paso a otro.
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Rama:** `punto_de_retorno`.
- **Qué pide DEV28** (documento 02, HU01, HU04, HU09 y HU14, P0):
  - limitar lo que se importa (tamaño, XML, gzip);
  - normalizar las rutas;
  - bloquear los enlaces que salen de la carpeta y las cargas que ejecutan código;
  - permisos locales.

  Archivos propuestos: `seguridad/io.py` y `tests/security`. Se verifica con **QA10** (rutas, entidades y límites), **QA20** (paquete alterado y pickle externo) y **QA29** (artefacto modificado, exportación con video, mismo destino).

## 1. En pocas palabras

- **DEV28 no se hizo en un solo paso.** Cada tarea que abría una puerta al programa (recibir el caso, importar aforos, simular, leer resultados, cargar modelos, exportar) puso su propia protección y sus pruebas de seguridad, desde DEV06 hasta DEV30. Esta acta junta todo y dice dónde está cada cosa.
- **Lo nuevo de esta acta es una guardia sobre todo el código** (`tests/security/test_dev28_fronteras.py`). Revisa cada uno de los 208 módulos de `src/semaforo` y falla si alguno, ahora o en el futuro:
  - lee XML sin protección;
  - lanza programas a través de la consola;
  - carga objetos que ejecutan código, como pickle, o ejecuta texto con `eval`;
  - abre conexiones de red;
  - descomprime archivos `.zip` o `.tar`.

  Hoy **ningún módulo lo hace**: 208 de 208 pasan.
- **Desvío del documento 02:** no existe un módulo `seguridad/io.py` único. Las protecciones están en los módulos que leen cada tipo de archivo (sección 3), y la guardia vigila que nadie se salte las reglas. Separarlas en un módulo nuevo obligaría a tocar decenas de archivos ya probados sin ganar protección.

## 2. Qué cubre cada protección

| Pide DEV28 | Dónde está | Qué prueba lo vigila |
|---|---|---|
| **XML sin entidades peligrosas** | Toda lectura de XML usa `defusedxml`: `caso/xml_input.py`, `caso/inventory.py`, `caso/sumo_config.py`, `simulacion/tripinfo.py`, `simulacion/replica.py`, `evaluacion/fcd.py`, `bd/carga/corridas.py`, `app/doctor.py` | QA10 (`test_tripinfo`, `test_sumo_config`, `test_inventory`, `test_reconcile`); la guardia de DEV28 prohíbe leer XML con la librería estándar |
| **Límite de tamaño, también al descomprimir gzip** | `caso/xml_input.py` cuenta los bytes ya descomprimidos; JSON hasta 4 MiB (`caso/json_input.py`); lectura acotada en 14 módulos | QA10 (`test_bounded_read`, 16 pruebas; `test_the_limit_counts_the_decompressed_bytes`) |
| **Rutas normalizadas, sin salir de la carpeta** | `trazabilidad/paths.py`: rechaza rutas absolutas, de unidad, UNC, `..` y caracteres de control; nombres publicados solo con `SAFE_FOLDER` | QA10 (`test_paths`, `test_run_inputs`) |
| **Enlaces y uniones que salen de la carpeta** | Se rechazan al recibir el caso, importar aforos, preparar una corrida, leer resultados, verificar, exportar y cargar la base (31 módulos revisan enlaces) | QA10 (pruebas de enlaces y uniones; en la validación del 2026-12-02 corrieron todas, ninguna se saltó) |
| **Sin consola ni comandos inyectados** | SUMO y git se lanzan con una lista de argumentos, nunca por la consola | QA10 (`test_the_process_is_launched_without_a_shell`, `test_names_with_shell_characters`); la guardia de DEV28 prohíbe `shell=True`, `os.system` y `os.popen` |
| **Cargas que ejecutan código** | Los modelos se guardan y leen solo como JSON nativo de XGBoost; un pickle no se carga (`aprendizaje/bundle.py`, `boosting.py`, `plan_choice.py`) | QA20 (`tests/security/test_dev16.py`, `test_dev17.py`, `test_adr13.py`); la guardia de DEV28 prohíbe `pickle`, `marshal`, `shelve`, `joblib`, `yaml`, `eval` y `exec` |
| **Paquete alterado** | El paquete del modelo y el modelo activo se verifican con su huella antes de usarse | QA20 (`test_dev17.py`; `test_dev21_modelo_activo.py`) |
| **Exportar sin videos, sin sobrescribir y verificable** | `trazabilidad/export.py`: lista de lo que se puede exportar; los videos nunca salen (Ley 29733); un destino existente no se toca; cada archivo con su huella | QA29 (`tests/security/test_dev21_export.py`, 18 pruebas; ensayo de DEV27 sobre copia) |
| **Permisos locales** | Lo publicado queda de solo lectura (`trazabilidad/fs.py`); la clave de la base, solo para el usuario (`bd/instalacion.py`); usuarios de la base con el mínimo permiso y lectura en modo solo lectura | `tests/security/test_bd_seguridad.py`; ensayos de daño de DEV16 a DEV21 |
| **Sin red** | El programa es local; PostgreSQL se usa en la misma laptop | La guardia de DEV28 prohíbe `socket`, `http`, `urllib`, `requests` y `httpx` |

## 3. Pruebas de seguridad que existen

`tests/security/` tiene 16 archivos, uno por tarea:

- DEV06 y DEV07: entradas y corridas;
- DEV09: informes;
- DEV11 a DEV21: escenarios, particiones, factibilidad, búsqueda, entrenamiento, paquetes, consultas, comparación y exportación;
- ADR13: el clasificador de planes;
- la base de datos;
- DEV28: la guardia nueva.

Muchas más están en `tests/unit`, según el módulo que prueban. El catálogo de QA (`tests/qa_catalog.py`) dice cuáles cuentan para QA10. La guardia de DEV28 se suma a QA10.

## 4. Resultado

- **La guardia nueva:** 229 de 229 pasan.
  - Hay 208 módulos y ninguno cruza una frontera prohibida.
  - Otras 20 pruebas comprueban que la guardia detecta cada uso prohibido y que deja pasar los usos seguros.
- **La validación completa de DEV29,** del 2026-12-02 a las 04:01 UTC, con el commit `7c060ea`, la de antes de la guardia: 6 234 pruebas pasan, 0 fallan y 1 se salta. El salto es una prueba que solo aplica fuera de Windows, y está declarado.
  - **QA10:** 128 pruebas clave, todas pasan.
  - **QA31:** 60 pruebas clave, todas pasan.
  - Registro en `docs/evidencia/20261202T040102Z_7c060eab/`.
- **La guardia se suma a QA10** en el catálogo. La próxima validación la cuenta ahí.

## 5. Lo que queda fuera

- **D4 de la base** (que PostgreSQL solo escuche en la propia laptop): el PO la dejó para el final del desarrollo (2026-12-01). Hoy la laptop se usa en redes cerradas: riesgo aceptado por el PO en DEV31 (D15).
- **Las pruebas de enlaces necesitan permiso para crear enlaces.** En esta laptop lo hay y corren todas. En una laptop sin ese permiso se saltan, y el salto está declarado.
- **Validez:** todo vale igual con datos reales. Las protecciones no dependen de los datos.

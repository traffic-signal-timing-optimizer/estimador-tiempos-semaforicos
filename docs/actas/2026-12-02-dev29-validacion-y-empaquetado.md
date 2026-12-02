Escrito para: el Product Owner (si la versión se puede revisar y entregar de forma repetible, y qué se decidió) y el equipo técnico (qué hace `check.ps1` ahora y qué se probó).

# Acta 2026-12-02: DEV29 · automatizar la validación y el empaquetado (F1 a F5)

- **Orden del PO:** «vamos a seguir con los pendientes técnicos» (2026-12-01, hora de Lima).
- **Decisiones del PO, del mismo día:**
  - guardar en git los `.drawio` y `docs/auditorias`, y dejar `.claude/` fuera;
  - agregar `coverage`;
  - marcar la versión como `v0.1.0` y subirla a GitHub;
  - **no** cargar las réplicas de DEV27 ni hacer D4 de la base por ahora.
- **Plan:** el del acta `2026-11-27-dev29-f0-plan.md`.
- **Rama:** `punto_de_retorno`.
- **Datos:** sintéticos; nada de esta tarea depende de ellos.

## 1. En pocas palabras

- **Un solo comando revisa todo:** `scripts\check.ps1`. Comprueba:
  - las versiones fijadas de las librerías;
  - el estilo y los tipos;
  - el esquema de la base;
  - **todas las pruebas, con su registro y la cobertura;**
  - los contratos.

  **Falla si una prueba falla o si alguna se salta por un motivo no declarado.**
- **Funciona en una carpeta nueva:** en un clon limpio, la instalación se hizo con `uv sync --locked` y la validación completa dio **6 459 pruebas que pasan y 5 saltos, todos declarados.**
- **Es repetible:** ver la sección 5 (F4).
- **La cobertura es del 94,5 %** de las líneas del programa. Solo informa; no decide.
- **La versión queda marcada como `v0.1.0`.**

## 2. F1: arreglar el comando

| Parte | Estado |
|---|---|
| (a) `pythonpath = ["."]` para que `pytest` cargue las ayudas de las pruebas | Hecho en F0 (`8e742fa`) |
| (b) Reconstrucción, paso P8: esperar hasta 10 s a que PostgreSQL termine de cerrar las conexiones | Hecho en DEV26 (`9e727d4`), con `tests/unit/test_dev29_p8_espera.py`. Era la causa de la prueba que a veces fallaba |
| (c) Comprobar las versiones | `check.ps1` corre `uv lock --check` (que `uv.lock` coincide con `pyproject.toml`) y `uv sync --locked --check` (que lo instalado coincide con `uv.lock`) |

**Hallazgo:** `uv sync --locked --check` falla después de **cualquier** cambio en `pyproject.toml`, aunque no toque las librerías, porque `uv` reinstala el propio proyecto. Pasó al agregar la configuración de cobertura. El comando ahora dice qué hacer: `uv sync --locked` (`7c060ea`).

## 3. F2: registro, saltos y cobertura (`fd7235b`)

- **`check.ps1` corre las pruebas a través de `scripts\evidencia.py`,** el registro de DEV10, con `--cobertura --estricto`.
  - **Sin opciones,** para el uso de todos los días: el registro queda en `datos\reportes\evidencia\`, fuera de git.
  - **Con `-Entrega`:** exige el árbol limpio y deja además `informe.md` y `registro.json` en `docs\evidencia\`, para guardarlos con el commit que se probó.
- **Validación «cumplida»** solo si no falla ninguna prueba de toda la suite y ningún salto queda sin declarar.
  - Antes solo se revisaban los saltos de las pruebas clave de QA01 a QA10.
  - **Los saltos por SUMO o PostgreSQL ausentes no se declaran,** porque el documento 03 no permite aprobar una entrega por un salto.
- **Salto declarado nuevo:** «`datos/` o `documentacion/` no está en esta copia».
  - Lo tienen las 4 pruebas que leen esas carpetas, que no viajan en git.
  - Las 2 pruebas del catálogo que leían la matriz de `documentacion/` fallaban en un clon. Ahora se saltan con ese motivo.
- **QA31 entra al catálogo** con sus pruebas clave:
  - corridas interrumpidas;
  - modelo activo;
  - restauración del respaldo, con `tests/unit/test_dev30_restaurar.py` (nuevo, 11 pruebas);
  - respaldos de la base;
  - espera de P8.

  El ensayo completo en carpeta limpia está en el acta de DEV30.
- **Librerías en el registro:** se agregan psycopg, numpy, scipy, xgboost y coverage.
- **Cobertura:** `coverage` 7.17.3, de PyPI oficial, con versión exacta y huella en `uv.lock`.
  - Las versiones 7.17.5 y 7.18.0 tenían menos de dos semanas.
  - **No cuenta** lo que corre en procesos aparte: la línea de comandos lanzada como programa y SUMO. Por eso los módulos `cli/` aparecen más bajos.

## 4. F3: prueba en destino

- **Clon limpio** de la rama en `D:\tmp\dev29-destino`, siguiendo el caso A del manual de instalación.
- **`uv sync --locked`:** 11 s, con las versiones de `uv.lock`.
- **`doctor`:** código 2 al principio, porque falta `datos\`. Es lo esperado, y el manual (4.3) lo dice. Con la carpeta vacía, «todo bien».
- **`check.ps1` completo:** «Todas las verificaciones pasaron», en 26 minutos.

| Resultado | Valor |
|---|---|
| Pruebas | 6 459 pasan, 0 fallan |
| Saltos | 5, todos declarados: 4 por `datos/` o `documentacion/` y 1 que solo aplica fuera de Windows |
| Cobertura | 94,5 % |
| Contratos | `passed`; omite la comprobación de trazabilidad porque falta `documentacion/matrices`, con AVISO |

- **Registros:** `datos/reportes/dev29/destino/`. El clon se borró al terminar.
- **Manual corregido** (`8d4b0a5`):
  - `uv sync --frozen` pasa a `uv sync --locked`, que además comprueba el lock; también en el README;
  - T13 tarda unos 26 minutos y termina con «Validación: cumplida»;
  - se agregó la referencia de esta prueba.

## 5. F4: repetibilidad

Ejecutado el 2026-12-02 sobre el commit `8d4b0a5`, en la copia de trabajo.

| Prueba | Veces | Resultado | Duración |
|---|---|---|---|
| Reconstrucción de la base (`tests/integration/test_bd_reconstruccion.py`, 18 pruebas) | 20 seguidas | **20 de 20 pasan**, 0 fallas | 106 a 155 s cada una |
| `check.ps1` completo | 2 seguidas | **2 de 2: «Todas las verificaciones pasaron»** | 25,5 y 25,2 minutos |

- **Cada validación:** 6 463 pruebas pasan, 0 fallan, 1 salto declarado (solo aplica fuera de Windows), 0 sin declarar. Validación cumplida. Cobertura del 94,5 % en las dos.
- **La prueba que a veces fallaba** (la reconstrucción, por el paso P8) no falló ninguna de las 20 veces. Queda confirmado el arreglo de DEV26.
- **Bases:** al terminar no quedó ninguna base de prueba. Están las mismas cuatro de antes: `semaforo` y las tres `semaforo_anterior_*`.
- **Registros:** `datos/reportes/dev29/f4/` (`resumen.txt`, un registro por corrida).

## 6. Validación en la copia de trabajo (con `-Entrega`)

- **Commit:** `7c060ea`.
- **Resultado:** 6 234 pruebas pasan, 0 fallan y 1 salto declarado. Validación cumplida. Cobertura del 94,5 %. Contratos 44 de 44.
- **Duración:** 25,7 minutos.
- **Registro:** `docs/evidencia/20261202T040102Z_7c060eab/`.
- Con el mismo commit también se guardó la guardia de DEV28: 229 pruebas más, que ya están en el conteo del clon.

## 7. Versión

La etiqueta `v0.1.0` coincide con `pyproject.toml` y se crea en el commit de esta acta. Se sube a GitHub con la rama, por orden del PO.

## 8. Lo que queda

- **QA31** de recuperación en carpeta limpia: cerrado en DEV30.
- **Sin revisión automática en GitHub:** el documento 03 acepta el comando local.
- **Validez:** todo vale igual con datos reales.

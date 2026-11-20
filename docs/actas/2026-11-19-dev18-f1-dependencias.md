Escrito para: el Product Owner (la consulta ya no arrastra la simulación) y el equipo técnico (qué se movió y cómo se vigila).

# DEV18 F1: la consulta sin dependencias de la simulación (I2 de DEV17)

- **Fecha:** 2026-11-19
- **Orden del PO:** «ok cierra DEV17 y empieza DEV18 F1» (2026-11-19).
- **Modelo:** Opus, como indica F0.
- **Rama:** `punto_de_retorno`. Sin push.
- **Datos:** no se produjo ni se cargó nada. La base no se tocó.

## 1. Qué pasaba

Al abrir el paquete del modelo (`aprendizaje/bundle.py`) se cargaban **79 módulos** del proyecto, entre ellos los de simulación, búsqueda de referencias y evaluación. El paquete no los usaba, pero la consulta de DEV18 no debe depender de ellos (regla de arquitectura y QA21: la consulta funciona sin SUMO).

Llegaban por dos caminos:

| Camino | Por qué |
|---|---|
| `bundle` → `datos/scenario_set.py` → `scenario_demand` → `simulacion.cohort` | Solo para usar el patrón de nombres de carpeta `SAFE_FOLDER` |
| `bundle` → `aprendizaje/dataset.py` → `referencias.label` → `referencias.selection` → `evaluacion` → `simulacion` | `dataset.py` juntaba el formato del conjunto con su armado, que sí lee las etiquetas |

## 2. Qué se cambió

| Cambio | Detalle |
|---|---|
| `SAFE_FOLDER` pasa a `trazabilidad/paths.py` | Junto a las demás reglas de rutas. Todos los módulos que lo usaban lo importan de ahí. El patrón no cambia |
| Módulo nuevo `aprendizaje/dataset_format.py` | El formato del conjunto (`Dataset`, `DatasetRow`, manifiesto), su identificador, `publish_dataset` y `read_dataset`. Solo depende de `dominio` y `trazabilidad` |
| `aprendizaje/dataset.py` | Queda con el armado (`build_dataset` y la lectura de etiquetas sin abrir la prueba). Vuelve a ofrecer los mismos nombres, así que el código que lo usaba no cambia |
| `train.py`, `boosting.py` y `bundle.py` | Importan el formato desde `dataset_format.py` |

**Nada cambia en el comportamiento.** Los identificadores y las huellas se calculan igual. Con los datos reales, el guion de F5 de DEV17 (`datos/evidencia/dev17-f5/propuestas_i3.py`) da el mismo resultado que antes del cambio:
- los paquetes corregidos tienen las reglas de DEV16;
- hay 0 diferencias en los 8 escenarios;
- los paquetes de F4 dan `MODEL_INCOMPATIBLE`.

**Resultado:** abrir el paquete carga ahora **26 módulos**: aprendizaje (formato, entradas, mediana, XGBoost y paquete), dominio y trazabilidad.

## 3. Cómo se vigila

`tests/unit/test_arquitectura.py` tiene dos pruebas nuevas:

- **`test_the_query_does_not_reach_simulation_search_or_evaluation`:**
  - sigue todas las cadenas de `import`, sin ejecutar el código, desde cada archivo de `estimacion` y desde lo que la consulta abre: el paquete del modelo, la lectura del caso, su orden de ajuste y las reglas;
  - falla si alguna cadena llega a `simulacion`, `referencias`, `evaluacion`, `app`, `cli` o `bd`, y muestra la cadena completa.
- **`test_the_indirect_detector_follows_a_chain`:** comprueba que el detector encuentra una cadena de tres eslabones.

**Contraprueba con el código real:** al dar como punto de partida el módulo que arma el conjunto, el detector encuentra las tres cadenas de la sección 1. Por ejemplo:

`simulacion ← evaluacion.run_metrics ← referencias.selection ← referencias.label ← aprendizaje.dataset`

La prueba anterior, que mira solo las importaciones directas, sigue igual.

## 4. Documentación

- `docs/arquitectura/arquitectura-tecnica.md`: la regla de `estimacion` vale también de forma indirecta.
- `AT1_paquetes.png`, regenerado con `scripts/graficos.py`: `referencias` y `evaluacion` ya no dependen de `datos`, porque `SAFE_FOLDER` salió de ahí. Quedan 43 dependencias.

## 5. Pruebas

- `tests/unit` y `tests/security`: 5 385 pasan (1 omitida, propia de otro sistema operativo). La prueba de los gráficos falló en la primera pasada porque corrió antes de regenerar `AT1`; repetida, pasan 10 de 10.
- ruff y pyright: sin errores.
- `scripts/graficos.py --comprobar`: los gráficos están al día.

## 6. Siguiente

F2: `estimacion/service.py`, con las pruebas de QA22. Espera la orden del PO.

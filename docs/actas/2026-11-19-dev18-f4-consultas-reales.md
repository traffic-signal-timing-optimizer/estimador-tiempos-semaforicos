Escrito para: el Product Owner (las consultas reales existen, coinciden con DEV16 y están en la base) y el equipo técnico (qué se publicó, qué se cargó y con qué evidencia).

# DEV18 F4: consultas reales, carga en la base y conciliación

- **Fecha:** 2026-11-19
- **Orden del PO:** «si, sigue con F4» (2026-11-19).
- **Modelo:** Opus. F0 indicaba Sonnet; se usó el de la sesión.
- **Rama:** `punto_de_retorno`. Sin push.
- **Código:**
  - `5fe7994`: carga de consultas;
  - `5049ecc`: corrección E2.
  Los dos se guardaron antes de producir los datos que dependen de ellos.

## 1. Carga de consultas en la base (código)

- **Formato de una consulta publicada:** pasa a `estimacion/store.py`. Incluye su manifiesto, cómo se publica y cómo se lee. Se mueve porque la base (`bd`) no puede importar `app`. El comando de F3 lo usa igual.
- **Unidad nueva `query`:** está en `bd/carga/consultas.py`. Lee la carpeta con `read_query` y da:
  - `aprendizaje.consultas`: la solicitud, el estado, la propuesta original, el plan final, los verdes, los tiempos por etapa y la versión de las reglas;
  - `aprendizaje.consulta_tramos`: una fila por tramo del caso;
  - `aprendizaje.consulta_reglas`: una fila por error o aviso, en su orden;
  - `simulacion.planes` y `plan_tramos`: el plan final, si lo hay.
- **Orden de carga:** la unidad espera a su paquete (`aprendizaje.modelos`). Se descubre y se carga después de los paquetes.
- **Esquema:** solo cambia la `fuente` de las tres tablas de consultas. El SQL no cambia y la huella sigue siendo `sql-afadf606c1a2065b`. **No se reconstruye la base.**
- **Pruebas:**
  - `tests/unit/test_bd_carga_consultas.py` (7);
  - `tests/unit` y `tests/security`: 5 450 pasan;
  - `pytest -m bd` en bases desechables, **antes** de tocar la base real: 161 de 161.

## 2. Consultas publicadas

Guiones y resultados en `datos/evidencia/dev18-f4/`:
- `consultas_f4.py`, `resumen_f4.json`, `consultas_f4.log` y `respuestas_f4.jsonl`;
- `comparar_f4.py` y `comparar_f4.json`;
- `otra_version_b.py`, con su `.json` y `.log`;
- las solicitudes, en `solicitudes/`.

Todas usan `plan estimate` con el plan vigente (`derivados/programas/caso-001/20261031T041338Z_63437585`).

| Consultas | Modelo | Estado | Salida |
|---|---|---|---|
| 8 escenarios de validación | Mediana (por defecto: `bundle-median-a755d0ee0cb62129`) | 8 `accepted`, ciclo 202 s | 0 |
| 8 escenarios de validación | XGBoost (`bundle-xgboost-78c65dfc4102fe1f`) | 8 `corrected`, ciclos de 173 a 229 s | 0 |
| P1-N085 al 10 % | Mediana y XGBoost | `accepted` y `corrected`, con `FUERA_DE_LO_APRENDIDO` | 0 |
| M01 a 9 999 veh/h | Mediana | `out_of_domain` | 0 |
| Otra versión del caso (9.9.9) | Mediana | `invalid_input` | 0 |
| Sin demanda (fuera de contrato) | Mediana | `invalid_input`, **no se publica** | 2 |

- **20 consultas publicadas.** Después, por la decisión de la sección 4, una más.
- **Comparación con la selección de DEV16** (`comparar_f4.json`): de las 16 consultas de validación, **16 tienen el mismo estado y 16 el mismo plan final.**
  - **Corrección del resumen:** el resumen de `consultas_f4.py` decía «24 comparadas, 16 iguales». Contaba por error al candidato `current_plan` de la selección, que es el plan actual y no un modelo. `comparar_f4.py` compara solo la mediana y XGBoost, y el guion quedó corregido.
- **Avisos en la validación:** en P2-N095 y P3-N055 los dos modelos avisan `FUERA_DE_LO_APRENDIDO`. Esas demandas de validación salen del rango de entrenamiento, y el modelo igual propone.
- **Plan vigente:** ninguna consulta recomienda mantener el plan actual. El tramo t3 del plan vigente difiere 11 s de lo propuesto (acta de F2).

## 3. Carga en la base

| Paso | Resultado |
|---|---|
| Recursos | 6,1 GB de memoria libre y 374 GB de disco; ningún otro proceso de Python ni de SUMO |
| Respaldo previo | `datos/reportes/bd/dev18-f4-20261119/respaldos/sql-afadf606c1a2065b/20261120T021027Z.dump` (327 MB, huella `d921857a…`, con su ficha) |
| 1.ª carga `20261120T021130Z_9c949fcc` | **21 cargadas:** los 2 paquetes corregidos de I3 y 19 consultas. 7 008 ya estaban. **1 no cargable:** la consulta de otra versión (E2). Salida 5 |
| Corrección E2 | Commit `5049ecc` |
| 2.ª carga `20261120T021500Z_74eb97dc` | 0 cargadas. La consulta sigue no cargable, porque la base no reintenta un archivo ya registrado así |
| Decisión del PO | `bd decidir`: `decision-20261120T022125Z-5bdb163a`, `discarded`, acta `2026-11-19-dev18-f4-decision-consulta.md` |
| Consulta repetida | `DEV18-F4-otra-version-b` → `invalid_input`, publicada |
| 3.ª carga `20261120T022234Z_ecd7ebb4` | **1 cargada**, 7 030 ya estaban, **0 pendientes**, 0 no cargables, 4 excluidas con decisión (las 3 de DEV00 y la consulta descartada). Huella de contenido `b9675f30…` |
| Consulta de solo lectura | 20 consultas (9 `accepted`, 9 `corrected`, 1 `invalid_input`, 1 `out_of_domain`); 180 filas de tramos; 8 avisos o errores (6 `FUERA_DE_LO_APRENDIDO`, 1 `INPUT_SCHEMA`, 1 `OUT_OF_DOMAIN`); 6 modelos, 4 de ellos paquetes |

**Hallazgo E2 (corregido):**
- **Qué pasaba:** el cargador exigía que la solicitud y la respuesta dijeran el mismo caso y versión. Una consulta de otra versión, rechazada justamente por eso, no se podía cargar.
- **Corrección:** ahora la solicitud y la respuesta solo comparten el `request_id`. Si el caso o la versión difieren, la respuesta debe ser `invalid_input`, y la fila queda con el caso de la respuesta.
- **Lo que queda:** como la base solo agrega filas, el archivo ya marcado no se podía recuperar. El PO decidió descartarlo y repetir la consulta.

## 4. Conciliación

`bd conciliar`: empezó a las 21:24 y terminó a las 00:16. Registro en `datos/reportes/bd/dev18-f4-20261119/conciliar.log`.

- **Estado:** `equal`, salida 0.
- **Revisado:** 139 361 archivos y 6 948 corridas. Las 6 948 se recalcularon, ninguna quedó sin verificar.
- **Diferencias:** 0.
- **Cobertura de lo publicado (7 035):**
  - 7 031 cargadas;
  - 4 excluidas con decisión;
  - 0 pendientes, 0 que faltan y 0 que sobran.
- **Manifiestos de métricas 1.0.0 sin huella del protocolo:** 130. Ya se conocían; no es un hallazgo nuevo.
- **`pytest -m bd` después de la carga:** 161 de 161 (`pytest_bd_despues.log`).

**F4 queda cerrada:** las consultas reales están publicadas, coinciden con DEV16 y están en la base. La base coincide por completo con los archivos.

## 5. Siguiente

F5: seguridad, ensayos de daño sobre consultas reales, inspección y cierre de DEV18 con su lista de aceptación.

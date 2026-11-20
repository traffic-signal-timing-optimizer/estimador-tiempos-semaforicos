Escrito para: el Product Owner (la consulta ya responde) y el equipo técnico (cómo está hecha y con qué pruebas).

# DEV18 F2: el servicio de consulta (`estimacion/service.py`)

- **Fecha:** 2026-11-19
- **Orden del PO:** «si, sigue con F2» (2026-11-19).
- **Modelo:** Opus. F0 indicaba Sonnet; se usó el de la sesión.
- **Rama:** `punto_de_retorno`. Sin push.
- **Datos:** no se publicó ni se cargó nada. La prueba con datos reales solo lee.

## 1. Qué hace

`estimate(solicitud, paquete, caso preparado)` responde con el contrato `response` v1.0.0, **sin SUMO ni búsqueda**. Recibe:
- la solicitud: el contenido del JSON, contrato `request` v1.0.0;
- el paquete ya abierto con `read_bundle`;
- el caso preparado con su orden de ajuste.

| Etapa | Qué revisa o hace | Si falla |
|---|---|---|
| `request` | La solicitud cumple su contrato, es del caso y versión, y su ventana de observación tiene zona horaria y termina después de empezar | `invalid_input` |
| `domain` | Una fila por movimiento con su composición; cada flujo dentro de los límites del caso | `invalid_input` u `out_of_domain` |
| `predict` | El modelo propone los tramos variables | `failed` (`PREDICTION_FAILED`) |
| `correct` | Reglas de DEV13 con el orden de ajuste del caso | `rejected`: una línea `PLAN_INFEASIBLE` por regla incumplida |
| `compare` | Si se da el plan vigente, ¿conviene mantenerlo? (D2) | — |

Cada etapa queda con su tiempo en `duration_ms` y el total. Ese tiempo es el costo que pide HU10.

**Decisiones de F0 aplicadas:**

| # | Cómo |
|---|---|
| D1 | Avisos en `errors`: `FUERA_DE_LO_APRENDIDO` si la demanda está dentro del caso pero fuera de lo aprendido, y `MANTENER_PLAN_ACTUAL`. El contrato no cambia |
| D2 | `KeepRule`: cada tramo variable 5 s o menos y el ciclo 10 s o menos. Las cifras se pueden cambiar, y un umbral negativo o que no es número se rechaza |
| D6 | Un rechazo es una respuesta con su estado, no una excepción |

**Lo que no es de la solicitud se lanza como error**, porque es configuración y no demanda:
- un paquete de otro caso, de otras reglas o con otros tramos da `MODEL_INCOMPATIBLE`;
- un plan vigente sin los tramos del caso da `INPUT_SCHEMA`.

**El plan vigente llega ya leído** (tiempos por tramo). Leerlo del programa publicado usa piezas de simulación y referencias, que la consulta no puede importar. Lo hará el comando de F3, en `app`, que sí puede.

**Archivos:**
- `estimacion/response.py`: el contrato `response`. Su esquema es **idéntico** al publicado en `schemas/response.schema.json`, salvo los textos de documentación.
- `estimacion/service.py`: la consulta.

**Dependencias:** importar el servicio carga 28 módulos del proyecto, ninguno de simulación, búsqueda, evaluación, comandos ni base. Lo vigila la prueba de importaciones indirectas de F1, que ahora también recorre el servicio.

## 2. Pruebas (`tests/unit/test_dev18_servicio.py`, 41)

| Grupo | Qué se comprueba |
|---|---|
| Contrato | El modelo es el contrato publicado; el ejemplo de `tests/fixtures/response.json` es válido |
| Consulta válida | Mediana y XGBoost: plan con todos los tramos, que cumple las reglas, con ciclo igual a la suma, verdes por grupo, propuesta original, versión de reglas e identificador del paquete; tiempos por etapa |
| **QA22** | Misma solicitud dos veces da la misma respuesta. Corregir el plan final otra vez lo deja `accepted` e igual. Propuestas fuera de límites (`1e308`, negativas, medio tick, 0, 500) quedan corregidas y cumplen las reglas. NaN, infinito o un modelo que falla dan `failed`. Lo irreparable se rechaza con su regla (`PLAN-05`). En un barrido de 32 propuestas, todo plan admisible cumple las reglas y los rechazos cuentan en la cobertura (`summarize`) |
| Solicitud | Fuera de contrato (origen, sin demanda, campo de más, texto, identificador numérico); otro caso o versión; ventana sin zona, que no es fecha o que termina antes: `invalid_input`, con el campo |
| Dominio | Falta un movimiento: `invalid_input`. Flujo de 1 300 veh/h con límite de 1 200: `out_of_domain`. Demanda baja: propuesta con `FUERA_DE_LO_APRENDIDO` (mediana y XGBoost) |
| D2 | A 5 s se recomienda mantener; a 6 s no. El límite del ciclo también cuenta. Sin plan vigente no se compara |
| Configuración | Paquete de otras reglas: `MODEL_INCOMPATIBLE`. Plan vigente incompleto: `INPUT_SCHEMA` |

**QA21** (SUMO inaccesible y ejecutor espía) es de F3, con el comando.

## 3. Con los datos reales

Guion y resultado: `datos/evidencia/dev18-f2/consultas_f2.py` y `.txt`. Usa:
- los paquetes corregidos de I3: `bundle-median-a755d0ee0cb62129` y `bundle-xgboost-78c65dfc4102fe1f`;
- el caso con el orden de ajuste del PO;
- el plan vigente (`derivados/programas/caso-001/20261031T041338Z_63437585`).

| Modelo | Escenarios de validación | Mismo estado que DEV16 | Mismo plan final que DEV16 | Recomienda mantener el plan actual |
|---|---|---|---|---|
| Mediana | 8 | **8** | **8** | 0 |
| XGBoost | 8 | **8** | **8** | 0 |

- **Por qué nunca recomienda mantener:** el plan vigente (t1 82, t3 45, t5 45, t7 10; ciclo 206 s) difiere de la mediana (t1 86, t3 34, t5 42, t7 16) en 11 s en t3, más que el límite de 5 s.
- **Demanda baja** (P1-N085-V01-S01 al 10 %):
  - **Mediana:** `accepted` con aviso. Ciclo 202 s.
  - **XGBoost:** `corrected` con aviso. Ciclo 174 s.
- **Tiempo de respuesta:** unos 1,2 ms con la mediana y 4,4 ms con XGBoost.

**Todo es sintético.** Ninguna cifra se presenta como observada en Lima.

## 4. Pruebas generales

- ruff y pyright: sin errores.
- `tests/unit` y `tests/security`: 5 426 pasan (1 omitida, propia de otro sistema operativo). En la primera pasada falló solo la prueba de los gráficos, porque `estimacion` ahora importa `aprendizaje` y `dominio`. Se regeneró `AT1_paquetes.png` y su descripción ya no dice «vacío hasta DEV18». Repetida, pasan 10 de 10.

## 5. Siguiente

F3: el comando `plan estimate --request --case --model`. Lee el caso, su orden y el plan vigente, publica cada consulta y prueba QA21 con SUMO inaccesible. Espera la orden del PO.

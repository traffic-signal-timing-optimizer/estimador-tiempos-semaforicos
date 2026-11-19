Escrito para: el Product Owner (qué se decidió y por qué) y el equipo técnico (qué hacer en F1 a F5).

# Acta 2026-11-19: DEV18 · F0 (decisiones, sin código)

- **Tarea:** DEV18, implementar la consulta local (HU10 y HU11; P0, tamaño M). Dependencias:
  - DEV13: cerrada;
  - DEV17: en cierre. **DEV18 empieza cuando cierre DEV17**, incluida la corrección I3 si el PO la aprueba.
- **Fuentes:**
  - documento 02 (DEV18, HU10 y HU11);
  - documento 03 (QA21 y QA22);
  - documento 01 (interfaz `estimate(request, bundle, case)`, CLI `plan estimate`, errores y vistas);
  - `schemas/request.schema.json` y `schemas/response.schema.json` (v1.0.0);
  - `docs/bd/esquema.toml` (`aprendizaje.consultas`, `consulta_tramos`, `consulta_reglas` y `simulacion.planes`);
  - las actas de DEV17 (F0, F4 y F5, hallazgos I1 e I2).
- **Autorización:** el PO aprobó las decisiones D1 a D6 tal como se recomendaron («acepto y las apruebo como lo recomiendas», 2026-11-19).
- **Datos:** todos sintéticos.
- **Modelo:** Opus.

## 1. Para qué sirve

Se da la demanda del cruce y el programa devuelve el ciclo y los verdes **sin ejecutar SUMO** (HU10). Distingue los planes aceptados, corregidos y rechazados (HU11).

| Estado | Cuándo |
|---|---|
| `accepted` | La propuesta del modelo ya cumple las reglas |
| `corrected` | Se ajustó con las reglas de DEV13 y el orden de ajuste del PO. Se guardan la propuesta original y el plan final |
| `rejected` | No se puede reparar |
| `invalid_input` | La demanda está mal escrita (falta un movimiento, una composición no suma 1…) |
| `out_of_domain` | La demanda supera los límites del caso |
| `failed` | Falla el modelo |

## 2. Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | El **aviso** de demanda fuera de lo aprendido y la recomendación de **mantener el plan actual** van en la lista `errors` de la respuesta, con códigos propios: `FUERA_DE_LO_APRENDIDO` y `MANTENER_PLAN_ACTUAL`. En una respuesta aceptada o corregida son observaciones, no errores | El contrato `response` v1.0.0 lo admite y la base ya lo guarda en `consulta_reglas`. No cambia el formato ni hay que reconstruir la base |
| D2 | Se recomienda **mantener el plan actual** cuando cada verde del plan final difiere **5 s o menos** del plan vigente y el ciclo **10 s o menos** | Pedido del PO en DEV17 F0. Las cifras las fijó el PO |
| D3 | Cada consulta dice qué paquete usa (`--model`). Por defecto se usa el ganador de DEV16, **la mediana**. XGBoost también se puede consultar | La mediana propone siempre lo mismo. XGBoost muestra cómo cambia la propuesta con la demanda |
| D4 | Cada consulta se guarda en `datos/derivados/consultas/<caso>/` (solicitud, respuesta y manifiesto) y se carga en la base: `consultas`, `consulta_tramos`, `consulta_reglas` y el plan en `simulacion.planes` | Trazabilidad (HU14). Las tablas ya existen |
| D5 | La declaración explícita de unidades del paquete (I1 de DEV17) queda para **DEV25** | La respuesta ya lleva sus unidades en el contrato: verdes y ciclo en segundos |
| D6 | Una consulta rechazada correctamente termina con código de salida **0**, con su estado en la respuesta | Documento 01, «Errores y códigos de salida» |

## 3. Fases

| Fase | Contenido | Modelo |
|---|---|---|
| F1 | **I2 de DEV17:** separar lo que necesita el paquete de lo que arma el conjunto, para que la consulta no cargue simulación, búsqueda ni evaluación. Prueba de importaciones indirectas en `test_arquitectura.py` | Opus |
| F2 | `estimacion/service.py`: revisar la solicitud y el dominio, abrir el paquete, proponer, corregir, avisar, comparar con el plan actual y medir el tiempo de cada etapa. Pruebas de QA22 | Sonnet |
| F3 | Comando `plan estimate --request --case --model`, con cada consulta publicada. Prueba de QA21 con SUMO inaccesible y un ejecutor espía | Opus |
| F4 | Consultas reales: los 8 escenarios de validación, demandas bajas y casos inválidos. Carga en la base y conciliación | Sonnet |
| F5 | Seguridad, ensayos de daño, inspección y cierre | Opus |

## 4. Aceptación de DEV18

DEV18 se acepta si se cumplen todas:
1. La consulta funciona con SUMO inaccesible y no llama al ejecutor (QA21).
2. Corregir dos veces la misma propuesta da lo mismo; todo plan aceptado o corregido cumple las reglas; los rechazos cuentan en la cobertura (QA22).
3. Los 8 escenarios de validación dan las mismas propuestas y correcciones que la selección de DEV16.
4. Una demanda baja recibe propuesta con el aviso `FUERA_DE_LO_APRENDIDO`.
5. Una demanda inválida o fuera de los límites del caso se rechaza con su código.
6. La base concilia sin diferencias.

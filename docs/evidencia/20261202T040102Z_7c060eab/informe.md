# Registro de ejecución de pruebas: 2026-12-02T04:01:02+00:00

Escrito para: el Product Owner y el equipo, para revisar el resultado de la suite y de los casos QA del catálogo.

> Este registro es evidencia. **No completa las tablas de resultados del Sprint 1:** eso lo hace el Product Owner a partir de este registro.

- **Validación:** cumplida (ninguna prueba falla y ningún salto queda sin declarar)
- **Resultado de la puerta:** sin fallos críticos (0 críticos, 0 mayores)
- **Commit:** `7c060eab84cb80f410b1bf4016636aad18028893`
- **Comando:** `python -m coverage run -m pytest -q tests`
- **Datos de prueba:** 33 archivos, identificador `9b53e878289f7ebd…`

## Entorno

| Dato | Valor |
|---|---|
| python | 3.12.3 |
| sistema | Windows 11 |
| sumo | 1.27.1 |
| memoria_disponible_mib | 4214 |
| semaforo | 0.1.0 |
| pydantic | 2.14.1 |
| defusedxml | 0.7.1 |
| psycopg | 3.3.8 |
| numpy | 2.5.4 |
| scipy | 1.18.1 |
| xgboost | 3.4.1 |
| pytest | 9.1.1 |
| hypothesis | 6.170.3 |
| coverage | 7.17.3 |

## Totales de la suite

6234 pasan, 0 fallan, 0 con error, 1 se saltan.

## Resultado por caso

| QA | Tipo | Tarea | Pruebas clave | Pasan | Fallan | Saltadas | Estado |
|---|---|---|---|---|---|---|---|
| QA01 | Unitario | DEV02 | 9 | 9 | 0 | 0 | cumplido |
| QA02 | Unitario | DEV02 | 44 | 44 | 0 | 0 | cumplido |
| QA03 | Unitario | DEV04 | 3 | 3 | 0 | 0 | cumplido |
| QA04 | Integración | DEV04 | 16 | 16 | 0 | 0 | cumplido |
| QA05 | Unitario | DEV04 | 4 | 4 | 0 | 0 | cumplido |
| QA06 | Unitario | DEV05 | 5 | 5 | 0 | 0 | cumplido |
| QA07 | Integración | DEV06, DEV07 | 10 | 10 | 0 | 0 | cumplido |
| QA08 | Integración | DEV07 | 25 | 25 | 0 | 0 | cumplido |
| QA09 | Integración | DEV08 | 14 | 14 | 0 | 0 | cumplido |
| QA10 | Seguridad | DEV00, DEV06, DEV07 | 128 | 128 | 0 | 0 | cumplido |
| QA31 | E2E y operación | DEV29, DEV30 | 60 | 60 | 0 | 0 | cumplido |

## Pruebas saltadas en toda la suite (declaradas)

| QA | Prueba | Motivo |
|---|---|---|
| — | `tests/unit/test_job.py::test_without_process_groups_nothing_is_attached` | la prueba solo aplica fuera de Windows |

## Fallos

Ninguno.

## Cobertura

94.5 % de las líneas de `src/semaforo` (22233 de 23528). Informa huecos, no bloquea. No cuenta lo que corre en procesos aparte (la línea de comandos lanzada como programa ni SUMO).

| Módulo con menos cobertura | % |
|---|---|
| `semaforo/__main__.py` | 0.0 |
| `semaforo/cli/evaluate_comandos.py` | 46.4 |
| `semaforo/bd/instalacion.py` | 47.2 |
| `semaforo/cli/calibrate_comandos.py` | 60.5 |
| `semaforo/app/calibration_commands.py` | 70.0 |
| `semaforo/cli/export_comandos.py` | 76.5 |
| `semaforo/cli/data_comandos.py` | 78.7 |
| `semaforo/app/doctor_probe.py` | 81.6 |
| `semaforo/bd/temporales.py` | 82.3 |
| `semaforo/cli/bd_comandos.py` | 82.5 |

## Ensayo de sensibilidad

No se ejecutó en esta corrida.

## Resumen de lo que demuestra cada caso

- **QA01:** Caso válido aceptado; copias con ID repetido o referencia inexistente rechazadas con campo y motivo
- **QA02:** Sin doble conteo de solapes; los inválidos nunca se aceptan
- **QA03:** 90 autos y 10 buses en 900 s: 400 veh/h, proporciones 0.9 y 0.1, original intacto
- **QA04:** Campo ausente, duplicado, -1, clase desconocida y fecha inválida: errores identificables, ninguna aceptación silenciosa
- **QA05:** Un cero conserva volumen 0 y composición nula; un faltante no se vuelve cero
- **QA06:** Control 100/0 y observado 90/5: error absoluto 10 y 5, relativo 0.1 y nulo, cobertura exacta
- **QA07:** `succeeded` solo si proceso y salidas son válidos; versión registrada; originales intactos
- **QA08:** Red inválida y salida truncada: `failed` con motivo, sin métricas
- **QA09:** Mismas entradas y semilla: iguales dentro de tolerancia, horas fuera
- **QA10:** Rutas, entidades y límites bloqueados; sin shell ni comando inyectado
- **QA31:** Corrida incompleta nunca succeeded; restauración verificada y reproducible; modelo activo con vuelta atrás compatible (el ensayo completo en carpeta limpia está en el acta de DEV30)

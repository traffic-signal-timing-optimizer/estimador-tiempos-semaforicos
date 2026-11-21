Escrito para: el Product Owner (si el procedimiento completo funciona de principio a fin) y el equipo técnico (pasos, tamaño y evidencia).

# DEV21 F4: recorrido completo de ENT1 en una carpeta limpia

- **Fecha:** 2026-11-21
- **Orden del PO:** la de todas las fases de DEV21 (2026-11-20).
- **Modelo:** Opus.
- **Rama:** `punto_de_retorno`. Sin push.
- **Commit:** `7408f7c`.
- **Datos:** sintéticos, con el cruce de demostración de dos movimientos (`tests/fixtures/sumo/demo`), **no Frutales**. Todo en una carpeta temporal; `datos/` y la base no se tocan.

## 1. En pocas palabras

- **El procedimiento completo de ENT1 funciona de una vez, en una carpeta vacía**, con SUMO real.
  - Hace caso, escenarios, partición, búsqueda, etiquetas, entrenamiento, paquete, modelo activo, consulta, comparación, las tres vistas, exportar, restaurar, repetir, cancelar y volver atrás.
- **Tardó 34 segundos.** En F0 calculé de 10 a 20 minutos, pero el cruce de prueba es muy pequeño.
- **Una sola fase queda vacía y se dice:** la selección entre candidatos (`model select`). ENT1, según el documento 03, es «generar fixture, ejecutar escenarios, reservar particiones, buscar referencias, entrenar y consultar». La selección se ejercitó en DEV16.

## 2. Los pasos (`tests/e2e/test_ent1_sintetico.py`)

| # | Paso | Cómo |
|---|---|---|
| 1 | Caso, red, orden de ajuste, rutas y tipos; plan vigente publicado; protocolo (B = 3, 2 semillas de búsqueda, 2 finalistas con 2 semillas) | Archivos y `publish_program` |
| 2 | 5 familias y 10 escenarios; partición por familias: 3 de entrenamiento, 1 de validación y 1 de prueba | `scenarios generate` y `splits create` |
| 3 | Búsqueda de referencia en SUMO de los 8 escenarios de entrenamiento y validación, y su etiqueta. **La familia de prueba no se busca** | `run_search` y `publish_label` |
| 4 | Conjunto, entrenamiento de la mediana y paquete | `build_dataset`, `model train` y `model package` |
| 5 | Modelo activo y una consulta que lo usa | `model activate` y `plan estimate`, sin `--model` |
| 6 | Comparadores (plan vigente y Webster) y comparación de desarrollo en SUMO, con semillas 4001 y 4002, distintas de las del protocolo | `evaluate run` |
| 7 | Las tres vistas | `report build`, `report query` y `evaluate report` |
| 8 | Exportar la comparación, verificarla y **restaurarla en otra carpeta limpia** | `export comparison` y `export verify` |
| 9 | Releer la comparación restaurada: recalcula filas, diferencias y resúmenes, y da **la misma huella** | `read_comparison` |
| 10 | **Repetir una corrida desde las entradas restauradas:** equivalente a la original | `run_prepared` y la réplica |
| 11 | **Tanda cancelada:** la corrida queda `cancelled`, nunca `succeeded` | `run_prepared` con cancelación |
| 12 | **Cambiar de modelo y volver atrás:** un segundo entrenamiento y su paquete, activar y volver | `model activate` y `model rollback` |
| 13 | **Vuelta atrás incompatible:** con el orden de ajuste cambiado, volver atrás se rechaza (`MODEL_INCOMPATIBLE`) | `model rollback` |

## 3. Resultado

Registro en `datos/evidencia/dev21-f4/puerta_y_recorrido.log`. Pasaron las 9 comprobaciones:
- la partición deja sin buscar la familia de prueba;
- el modelo se entrenó, se empaquetó y se activó, y la consulta lo usó («activo»);
- la comparación corrió todos los planes con la misma demanda, sin fallos, y Webster se evaluó;
- las tres vistas se publicaron. La de construcción tiene una sola fase vacía, la selección, y lo dice;
- la exportación se restauró en una carpeta limpia con la misma huella, sin salidas completas;
- la corrida repetida desde lo restaurado es equivalente;
- la corrida cancelada no quedó como terminada;
- el cambio de modelo y la vuelta atrás funcionaron;
- la vuelta atrás a un modelo incompatible se rechazó.

**Tiempo:** 31 s de preparación, que es casi todo SUMO, y 3 s de comprobaciones.

## 4. Lo que cambió en el código

- **`plan estimate` usa el modelo activo por defecto también desde el código, no solo desde la línea de comandos** (D5). Antes, la función tomaba la mediana más reciente. Sin modelo activo da lo mismo que antes. Lo encontró este recorrido.

## 5. Pruebas

- El recorrido se marca con `sumo` y corre con `pytest -m sumo tests/e2e/test_ent1_sintetico.py`.
- **Resultados:**
  - `tests/unit` y `tests/security`: 5 631 pasan y 1 se omite;
  - ruff y pyright, sin errores.

**Evidencia:** `datos/evidencia/dev21-f4/`.

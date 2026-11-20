Escrito para: el Product Owner (los paquetes reales ya existen y la base los tiene) y el equipo técnico (qué se publicó, qué se cargó y con qué evidencia).

# DEV17 F4: paquetes reales, carga en la base y conciliación

- **Fecha:** 2026-11-19
- **Orden del PO:** «si, sigue con F4» (2026-11-19).
- **Modelo:** Opus. F0 indicaba Sonnet; se usó el de la sesión.
- **Rama:** `punto_de_retorno`. Sin push.
- **Código:** commit `6eaaa81`, guardado antes de producir datos.

## 1. Carga de paquetes en la base (código)

**Unidad nueva `bundle`** (`bd/carga/aprendizaje.py`, `bundle_unit`):
- Lee la carpeta del paquete con `read_bundle`, es decir, con todas las comprobaciones de F2 y contra el caso de la base.
- Da **una fila nueva** de `aprendizaje.modelos` (D4):
  - el identificador del paquete y su estado (`draft`);
  - el contrato completo;
  - todos los archivos con su huella;
  - el entorno;
  - el **dominio** y la **huella del paquete**.
- Las filas de DEV16 no se tocan.
- Espera a su entrenamiento.

**Dónde entra:**
- El catálogo (`fuentes.py`) la descubre en `datos/derivados/paquetes/`, después de las selecciones.
- El motor (`motor.py`) la carga en ese orden y la salta rápido si ya está.
- Como la cobertura de la conciliación sale del catálogo, los paquetes quedan conciliados sin más cambios.

**Diccionario:** la fuente de `aprendizaje.modelos` ahora dice que, desde DEV17 F4, hay una fila por paquete. El SQL no cambia, así que la huella del esquema sigue siendo `sql-afadf606c1a2065b`. **No se reconstruye la base.**

**Pruebas:**
- `tests/unit/test_bd_carga_aprendizaje.py`, con 5 pruebas nuevas:
  - los paquetes se descubren después de la selección;
  - la unidad de la mediana y la de XGBoost;
  - la fila es nueva y las de DEV16 siguen sin dominio;
  - un paquete alterado no se carga.
- `tests/unit` y `tests/security`: 5 362 pasan.
- `pytest -m bd` en bases desechables, **antes** de tocar la base real: **161 de 161 pasan**, incluida la prueba inestable de reconstrucción.

## 2. Paquetes publicados

Se publicaron con el comando de F3, `python -m semaforo model package` (respuestas en `datos/reportes/bd/dev17-f4-20261119/package_*.json`):

| Modelo | Paquete | Carpeta | Archivos | Huella del paquete |
|---|---|---|---|---|
| Mediana | `bundle-median-dcac1d5271eba561` | `derivados/paquetes/caso-001/20261119T211854Z_385fdf2b` | 3 | `385fdf2b1e35f16a…` |
| XGBoost | `bundle-xgboost-76232f463817888d` | `derivados/paquetes/caso-001/20261119T211857Z_2a82cb0a` | 7 | `2a82cb0a38142148…` |

Los identificadores son **los mismos que dio el ensayo de F2** en una carpeta temporal. Armar el paquete se repite.

## 3. Las propuestas son las de DEV16

Guion y resultado: `datos/evidencia/dev17-f4/`.

- **Comparación con DEV16:** para cada escenario de validación se compararon los verdes que propone cada paquete abierto con los que registró la selección de DEV16 (`selection-4207f71bb29cce5a`, verdes originales, antes de la corrección).

  | Modelo | Escenarios comparados | Diferencias |
  |---|---|---|
  | Mediana | 8 | **0** |
  | XGBoost | 8 | **0** |

- **Demanda baja (D1):** se probó el escenario de validación P1 al 85 %, reducido al 10 %.
  - Los dos paquetes la **aceptan** y proponen verdes.
  - Avisan que 24 entradas quedan fuera de lo aprendido: las de flujo, mucho menores que las de entrenamiento.
  - La mediana propone su plan fijo (t1 86 s, t3 34 s, t5 42 s, t7 16 s).
  - XGBoost propone t1 69,7 s, t3 31,2 s, t5 32,7 s y t7 16,2 s.

  Es una extrapolación: el modelo nunca vio poca demanda (sección 3 del acta de F0).

## 4. Carga en la base

| Paso | Resultado |
|---|---|
| Recursos | 6,1 GB de memoria libre y 375 GB de disco; ningún otro proceso de Python |
| Respaldo previo | `datos/reportes/bd/dev17-f4-20261119/respaldos/sql-afadf606c1a2065b/20261119T212028Z.dump` (327 MB, con su ficha) |
| `bd cargar --sueltas` | `20261119T212128Z_fe9577e1`, completa: **2 unidades cargadas** (los dos paquetes), 7 006 ya estaban, 0 pendientes, 0 rechazadas, 3 excluidas con decisión (las de DEV00). Huella de contenido `81367b88052f391e44a3bdf9f81c4a17f8ee956f66896cae5d52db2f6a2d88d8` |
| Consulta de solo lectura | `aprendizaje.modelos` tiene 4 filas: los 2 modelos de DEV16 (borrador, sin dominio) y los 2 paquetes (borrador, con dominio y huella del paquete) |
| `bd conciliar` | Ver sección 5 |

## 5. Conciliación

`bd conciliar`, de 16:24 a 19:17, salida 0. Registro: `datos/reportes/bd/dev17-f4-20261119/conciliar.log`.

| Dato | Valor |
|---|---|
| Estado | **`equal`: la base coincide con los archivos** |
| Archivos revisados | 139 286 |
| Corridas | 6 948, todas recalculadas, 0 sin verificar |
| Diferencias | **0** |
| Cobertura de lo publicado | 7 011: 7 008 cargadas, 3 excluidas con decisión (DEV00), 0 pendientes, 0 faltan, 0 sobran |
| Manifiestos de métricas 1.0.0 sin huella del protocolo | 130 (los de siempre, anteriores a esa huella) |

Después: `pytest -m bd`, 161 de 161 (`pytest_bd_despues.log`).

**Nota posterior (F5, hallazgo I3):** estos dos paquetes declaran las reglas sin el orden de ajuste del PO. Siguen en la base como registro, pero la consulta no los acepta. Los reemplazan los paquetes que se publican al cerrar DEV17 (acta de F5).

## 6. Siguiente

F5: seguridad, ensayos de daño sobre los paquetes reales, inspección contra la documentación y el caso, y cierre de DEV17 con su lista de aceptación.

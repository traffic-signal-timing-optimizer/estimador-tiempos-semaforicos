Escrito para: el Product Owner (qué se puede exportar y repetir) y el equipo técnico (lista permitida, pruebas y ensayo).

# DEV21 F2: exportar evidencia y repetir corridas

- **Fecha:** 2026-11-21
- **Orden del PO:** la de todas las fases de DEV21 (2026-11-20).
- **Modelo:** Opus.
- **Rama:** `punto_de_retorno`. Sin push.
- **Commit:** `921a745`. Las correcciones de F5 están en `680ed0f` (E1) y `2cfc700` (E2: `escenarios/`).
- **Datos:** copias en `d:/tmp`. `datos/` no se tocó.

## 1. En pocas palabras

- **`export` saca una copia ordenada, con la huella de cada archivo**, de una corrida, una consulta, un modelo o una comparación.
  - **De cada corrida va solo el resumen**, como decidió el PO (D3): sus entradas y sus cifras medidas. Las salidas completas de SUMO quedan fuera, y el paquete dice que faltan y por qué.
- **Nunca se exportan videos, originales ni salidas completas.** Tampoco se sobrescribe un destino ni se exporta dentro de `datos`.
- **`reproduce` vuelve a simular una corrida y la compara con la original.** En el ensayo, una corrida real de F3 de DEV20 salió **equivalente**.

## 2. Qué se hizo

| Pieza | Qué hace |
|---|---|
| `trazabilidad/export.py` | `export_files`:<br>- copia a una carpeta **nueva** solo lo de la **lista permitida**: `casos/`, `escenarios/` (desde F5, `2cfc700`, como decía D3), `derivados/` y, de cada corrida, `manifest.json` e `inputs/`;<br>- escribe `exportacion.json` con las reglas, lo que quedó fuera y la huella de cada archivo.<br>`read_export` verifica el paquete: exactamente esos archivos, sin cambios y dentro de la lista. Un video se rechaza por su extensión, esté donde esté. |
| `app/export_commands.py` | Qué lleva cada objeto, leído antes con su lector oficial (lo alterado no se exporta):<br>- **corrida:** manifiesto, entradas, métricas y caso;<br>- **consulta:** la consulta, su paquete y el caso;<br>- **modelo:** el paquete y el caso;<br>- **comparación:** la comparación, sus consultas con sus paquetes, el resumen de cada corrida y el caso.<br>`reproduce_run` simula con las mismas entradas y semilla, y compara con la réplica de DEV08: primero las huellas, después las salidas dentro de la tolerancia, sin comparar horas. |
| CLI | `export run / query / model / comparison --destination`, `export verify --package` y `reproduce --run-id`. |
| Documento 01 | La tabla de comandos, con los nombres reales. |

## 3. Ensayo con datos reales

Hecho con el código de `921a745`, en `d:/tmp/f2final`. Registro en `datos/evidencia/dev21-f2/ensayo_final.log`.

| Qué | Resultado |
|---|---|
| Exportar la corrida `20261120T142903Z_simulation_9fe3fe39` | 13 archivos, 882 KB. «Queda fuera: las salidas completas de SUMO de 1 corrida» |
| Exportar la consulta `20261120T140838Z_52ce0a04` | 14 archivos, 292 KB (con su paquete) |
| Exportar el modelo de la mediana | 7 archivos, 112 KB |
| Exportar un paquete anterior al orden de ajuste | Rechazado: `MODEL_INCOMPATIBLE` (salida 3) |
| Exportar la comparación de F3 de DEV20 | **4 753 archivos, 402 MB**, con las 468 corridas en resumen. Completas serían unos 750 MB |
| Verificar cada paquete | Íntegro, los cuatro |
| Exportar otra vez al mismo destino | `RUN_EXISTS` (salida 5): no se sobrescribe |
| Exportar dentro de `datos` | `PATH_NOT_ALLOWED` (salida 5) |
| `reproduce` de la corrida, en una copia | La corrida nueva terminó y la réplica dio **equivalente** (salida 0) |

## 4. Pruebas

`tests/security/test_dev21_export.py`, 31 pruebas en F2:
- 14 rutas que nunca se exportan:
  - originales, videos con cualquier mayúscula;
  - salidas de una corrida, otros archivos de la corrida;
  - `reportes/`, `evidencia/`;
  - rutas con `..` o absolutas;
- 4 rutas que sí se exportan;
- paquete con su huella, destino existente o dentro de `datos`, archivo que falta, video pedido;
- paquete alterado, con un archivo de más o de menos, con un video agregado y su huella rehecha;
- corrida exportada con su resumen, corrida alterada, carpeta fuera de su familia;
- solo se repite una corrida que terminó bien, y la repetición usa sus entradas;
- la línea de comandos.

En F5 se agregaron 2 más (E1).

**Una corrección en la revisión de F2.** La línea de comandos llamaba directo a `trazabilidad`, y la regla de capas (ADR01) no lo permite. Lo detectó `test_arquitectura` y se corrigió antes del commit.

**Resultados:**
- `tests/unit` y `tests/security` pasan;
- ruff y pyright, sin errores.

**Evidencia:** `datos/evidencia/dev21-f2/`.

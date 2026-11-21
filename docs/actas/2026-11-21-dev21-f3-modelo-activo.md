Escrito para: el Product Owner (cómo se cambia de modelo y se vuelve atrás) y el equipo técnico (puntero, comprobaciones y pruebas).

# DEV21 F3: modelo activo y vuelta atrás

- **Fecha:** 2026-11-21
- **Orden del PO:** la de todas las fases de DEV21 (2026-11-20).
- **Modelo:** Opus.
- **Rama:** `punto_de_retorno`. Sin push.
- **Commit:** `9a1f103`. El valor por defecto de la consulta se completó en `7408f7c` (F4).
- **Datos:** el ensayo se hizo en una copia (`d:/tmp/f3ensayo_dev21`). **En `datos/` no hay modelo activo:** la consulta sigue usando la mediana más reciente compatible, como antes.

## 1. En pocas palabras

- **Ahora hay un «modelo activo» por caso.** La consulta lo usa si no se le pide otro.
- **Para activarlo, primero se comprueba** que el paquete esté intacto y que sea del mismo caso, reglas y orden de ajuste. Si no, el puntero queda como estaba.
- **Se puede volver al anterior**, también comprobándolo. Si el anterior ya no sirve (por ejemplo, porque el caso cambió), se detiene.
- **Cada cambio queda anotado** en un historial que solo crece.
- **Nada de esto toca** los paquetes, las consultas ni las métricas publicadas.

## 2. Qué se hizo

| Pieza | Qué hace |
|---|---|
| `aprendizaje/active_model.py` | Guarda en `derivados/modelo_activo/<caso>/` dos archivos:<br>- `active_model.json`: el paquete activo, su huella, su estado y el anterior;<br>- `historial.jsonl`: una línea por cambio.<br>`activate` abre el paquete con `read_bundle` contra el caso vigente y recién entonces reemplaza el puntero de una vez (`os.replace`). `rollback` vuelve al anterior con la misma comprobación; dos veces, regresa al de antes. `active_bundle` vuelve a comprobar el paquete activo cada vez que se usa, también su huella. |
| CLI | `model activate --bundle --case`, `model rollback --case` y `model active --case` (dice cuál está activo y si todavía se puede abrir). Un borrador se puede activar y se avisa: «borrador: no está congelado». |
| `plan estimate` | Sin `--model`, usa el modelo activo. Si no hay ninguno, usa la mediana más reciente compatible, como antes, y lo dice. La respuesta registra de dónde salió el paquete (`model_source`). |
| Documentos 01 y 03 | Los comandos, el puntero y el historial. |

**Una decisión de diseño:** el puntero no se carga en la base. Es un estado de operación, no evidencia. Lo que la consulta usó queda en su propio manifiesto, que sí se carga.

## 3. Ensayo con los paquetes reales de DEV17

Registro en `datos/evidencia/dev21-f3/ensayo.log`.

| Paso | Resultado |
|---|---|
| `model active`, al empezar | «No hay modelo activo para este caso» |
| Activar el paquete anterior al orden de ajuste | Rechazado: `MODEL_INCOMPATIBLE` (salida 3). El puntero no se creó |
| Activar la mediana (`20261120T002505Z_6a96eed3`) | Activo: `bundle-median-a755d0ee0cb62129` (borrador); anterior: ninguno |
| Activar XGBoost (`20261120T002508Z_c021b024`) | Activo: XGBoost; anterior: la mediana |
| `model rollback` | Activo: la mediana otra vez; anterior: XGBoost |
| Historial | 3 líneas: activar, activar, volver atrás |

## 4. Pruebas

`tests/unit/test_dev21_modelo_activo.py`, 11 pruebas:
- activar, cambiar y volver atrás dos veces, sin tocar nada de lo publicado;
- un paquete incompatible, alterado o fuera de `derivados/paquetes/<caso>` no se activa y el puntero no cambia;
- volver a un anterior alterado se detiene;
- sin anterior, no hay a cuál volver;
- **si el caso cambia de orden de ajuste, volver atrás a un paquete hecho con el orden viejo se rechaza** (`MODEL_INCOMPATIBLE`), y `model active` avisa que el activo tampoco sirve ya (QA31);
- la consulta usa el activo o, sin activo, la mediana más reciente, y lo dice;
- un paquete activo que cambió detiene la consulta;
- un puntero con una ruta fuera de lugar no se usa;
- la línea de comandos.

**Resultados:**
- `tests/unit` y `tests/security`: 5 631 pasan y 1 se omite;
- ruff y pyright, sin errores.

**Evidencia:** `datos/evidencia/dev21-f3/`.

Escrito para: el Product Owner (qué se puede hacer ya con comandos del programa) y el equipo técnico (cómo se usan y con qué evidencia).

# DEV17 F3: comandos `model`

- **Fecha:** 2026-11-19
- **Orden del PO:** «si, sigue con F3» (2026-11-19).
- **Modelo:** Opus. F0 indicaba Sonnet; se usó el de la sesión.
- **Rama:** `punto_de_retorno`. Sin push.
- **Código:** commit `aa3c4d8`, más la corrección de la regla de importación en el commit de esta acta.
- **Resuelve:** D7 de F0, que incluye los pendientes P2 (comandos) y P3 (Python y sistema operativo) de DEV16.

## 1. Los comandos

`python -m semaforo model <acción>`. Como todos los comandos del proyecto, escribe un JSON con su `exit_code` por la salida estándar y un resumen por la de error.

| Acción | Opciones | Qué hace |
|---|---|---|
| `train` | `--dataset`, `--algorithm median\|xgboost`, `--config` (opcional, solo XGBoost) | Entrena con un conjunto publicado y publica el entrenamiento. Sin `--config`, usa las 12 configuraciones de D14 |
| `select` | `--dataset`, `--config`, `--proposals-only`, `--workers` (1 a 4), `--min-free-mb` | Lo que DEV16 F4 hizo con un guion: propone, corrige, simula en validación, elige y publica la selección. Usa SUMO. Con una bitácora anterior, no repite lo ya simulado |
| `package` | `--dataset`, `--training`, `--case` | Publica el paquete (borrador) de un entrenamiento y lo vuelve a abrir |
| `freeze` | `--bundle`, `--dataset`, `--protocol`, `--case` | Publica el paquete congelado. Sale con 6 si el protocolo no está congelado |
| `verify` | `--bundle`, `--case` | Abre un paquete con todas las comprobaciones de F2 |

**Códigos de salida:**
- 0: hecho;
- 2: entrada inválida;
- 3: modelo incompatible o falta SUMO;
- 4: falló una simulación;
- 5: algo alterado, ruta no permitida o carpeta que ya existe;
- 6: congelar sin el protocolo congelado.

**Diferencias con el contrato de la CLI (documento 01, `model train / select --dataset --split --config`):**

| # | Qué | Por qué |
|---|---|---|
| E1 | No hay `--split` | El conjunto ya fija su partición (`split_id`, verificado al leerlo). Pedirla otra vez solo permitiría que no coincidan |
| E2 | `select --config` es un archivo JSON con los insumos: caso, orden de ajuste, protocolo, escenarios, rutas, tipos, plan actual, candidatos y bitácora. También lleva las **opciones de SUMO del caso** y la regla de selección | Las opciones de SUMO (por ejemplo, `lateral-resolution`) son del cruce y no pueden ir en el código. Antes estaban en un guion del piloto |
| E3 | Se agregan `package`, `freeze` y `verify` | El contrato dice que `model` da «paquete y registro de selección» |
| E4 | `select` ya no baja la prioridad del proceso en Windows, como hacía el guion | Es un ajuste del equipo, no del cálculo. Se puede volver a agregar si hace falta |

El entorno de cada entrenamiento y de cada paquete guarda **Python y el sistema operativo** (P3). Los entrenamientos de DEV16 no los tenían.

## 2. Ensayo con los datos reales de DEV16

Guion y resultado: `datos/evidencia/dev17-f3/`. Se usó un espacio de trabajo temporal, así que no se publicó nada en `datos/derivados/`.

| Comando | Resultado |
|---|---|
| `model train --algorithm median` | `model-median-103cf4603a5d6b3d`: `modelo.json` **idéntico byte a byte** al de DEV16 |
| `model train --algorithm xgboost` | `model-xgboost-a4c5f72c48b3a665`: el modelo, los 4 regresores y la validación cruzada **idénticos byte a byte** a los de DEV16 |
| Entorno registrado | `python 3.12.3`, `os Windows 11` |
| `model select` con una **copia** de la bitácora de DEV16 F4 | `selection-4207f71bb29cce5a`, **la misma de DEV16**. Ganó la mediana. Leyó 24 propuestas y 312 semillas de la bitácora y **no simuló nada**: el ensayo se habría cortado si lo intentaba |

## 3. Pruebas

- **`tests/unit/test_cli_model.py` (9):**
  - `train` publica la mediana y XGBoost, con Python y el sistema operativo;
  - la mediana no acepta `--config`;
  - `package`, `verify` y `freeze` (salida 6 con el protocolo en borrador, 0 congelado);
  - un paquete alterado sale con 5;
  - `select` propone, y con la simulación reemplazada por una falsa, elige y publica;
  - una regla desconocida sale con 2;
  - `--workers` va de 1 a 4.
- **`test_arquitectura.py`:** detectó que la CLI importaba un tipo de `aprendizaje`. Se corrigió: la CLI solo importa `app` (ADR01).
- **`tests/unit` y `tests/security`:** 5 357 pasan (1 omitida, propia de otro sistema operativo).
- **ruff y pyright:** sin errores.
- **Documentación:** `docs/arquitectura/arquitectura-tecnica.md` agrega el grupo `model` y sus códigos. El gráfico de paquetes (AT1) se regeneró.

## 4. Lo que queda

- **Los guiones `scripts/dev16_*.py` se conservan** como evidencia de cómo se hizo DEV16. Ya no hacen falta para repetirlo.
- **Siguiente, F4:** publicar los paquetes reales de la mediana y de XGBoost con `model package`, comprobar las propuestas, cargarlos en la base (D4) y conciliar.

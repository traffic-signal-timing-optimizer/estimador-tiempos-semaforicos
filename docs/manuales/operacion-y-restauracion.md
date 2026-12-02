Escrito para: el Product Owner y cualquier persona que deba usar, respaldar o recuperar el estimador en esta laptop o en otra, paso a paso y sin conocer el código.

# Manual: operación, respaldo y restauración

Este manual dice cómo usar el estimador día a día, cómo guardar una copia de la versión aceptada y cómo recuperarla si algo se pierde. Cada comando de las secciones 2 a 5 **se probó el 2026-12-01 (hora de Lima; 2026-12-02 en UTC)** (acta `2026-12-01-dev30-operacion-y-restauracion`):

- en esta laptop;
- en una carpeta limpia (`D:\tmp\dev30-limpia`), restaurada desde el respaldo.

La excepción es la sección 5.4, que lo dice.

Para instalar los programas (Python, uv, PostgreSQL y SUMO) en una laptop nueva, siga primero [instalacion-en-otra-laptop.md](instalacion-en-otra-laptop.md).

**Convenciones:**

- Todos los comandos se escriben en **PowerShell**, dentro de la carpeta del proyecto: `D:\UPC\2026_01\Proyecto_de_investigacion_1\desarrollo\estimador-tiempos-semaforicos`.
- `python` significa `.venv\Scripts\python.exe`, el Python del proyecto.
- El caso de Frutales es `datos\casos\caso-001\case.json`.

---

## 1. Qué hay que cuidar

| Qué | Dónde | Si se pierde |
|---|---|---|
| El código | GitHub y la carpeta del proyecto | Se recupera de GitHub o del respaldo |
| Los datos y la evidencia | `datos\` | **Es lo único que no se puede regenerar sin volver a simular.** La base se regenera desde aquí |
| La base de consulta | PostgreSQL, en `D:\pgdata\semaforo` | Se recupera de su respaldo o se regenera desde `datos\` |
| Los videos | `datos\originales\` | **No entran en este respaldo.** Se guardan aparte, con la autorización de la Ley 29733 |
| Las contraseñas de la base | `%APPDATA%\postgresql\` | Se crean de nuevo con `bd iniciar`. Nunca se copian |

---

## 2. Uso diario

### 2.1 Comprobar que todo está bien

```powershell
.venv\Scripts\python.exe -m semaforo doctor
```

Tiene que terminar en «Diagnóstico todo bien (código de salida 0)». Si algo sale en «mal», no siga y revise lo que indica.

### 2.2 Pedir un plan de semáforo (consulta)

```powershell
.venv\Scripts\python.exe -m semaforo plan estimate --request <solicitud.json> --case datos\casos\caso-001\case.json
```

- **Qué modelo usa:** sin `--model`, usa el **modelo activo**. Si no hay modelo activo, usa la mediana más reciente, y lo dice.
- **Qué responde:** el ciclo y los verdes, el estado y los avisos. El estado puede ser:
  - `accepted`: aceptado tal cual;
  - `corrected`: corregido para cumplir las restricciones;
  - `rejected`: rechazado, con el motivo.
- **Avisos:** por ejemplo, `FUERA_DE_LO_APRENDIDO` significa que la demanda está fuera de lo que el modelo vio al aprender, y que la propuesta es menos confiable.
- **Dónde queda:** cada consulta se guarda en `datos\derivados\consultas\caso-001\`.
- **El identificador:** cada solicitud necesita un `request_id` nuevo. Uno repetido se rechaza.

### 2.3 Ver, cambiar y devolver el modelo activo

```powershell
.venv\Scripts\python.exe -m semaforo model active   --case datos\casos\caso-001\case.json
.venv\Scripts\python.exe -m semaforo model activate --bundle datos\derivados\paquetes\caso-001\<carpeta> --case datos\casos\caso-001\case.json
.venv\Scripts\python.exe -m semaforo model rollback --case datos\casos\caso-001\case.json
```

- **Antes de cambiar,** `activate` comprueba que el paquete esté intacto y que sea del mismo caso. Si no lo es, no cambia nada.
- **`rollback`** vuelve al modelo anterior. Si el anterior ya no sirve, por ejemplo porque cambió el caso, se detiene.
- **Historial:** cada cambio queda anotado en `datos\derivados\modelo_activo\caso-001\historial.jsonl`.
- **Paquetes de la prueba final (DEV26):**
  - el clasificador de planes está en `20261129T182158Z_20b1473b`;
  - la mediana está en `20261129T030800Z_8d2f2caa`.

### 2.4 Simular un plan en SUMO

```powershell
.venv\Scripts\python.exe -m semaforo simulate run --inputs <carpeta de entradas>
```

- **Dónde queda:** la corrida se publica en `datos\ejecuciones\<run_id>\` con su estado:
  - `succeeded`: terminó bien;
  - `failed`: falló, con su código, por ejemplo `SIM_TIMEOUT` si pasó el tiempo máximo;
  - `cancelled`: se canceló con Ctrl+C.
- **Tiempo máximo:** 900 s por defecto. Se cambia con `--wall-timeout`.
- **Reintentar:** una corrida que falló se repite con `--retry-of <run_id>`. Se crea una corrida nueva, y la anterior no se borra.

### 2.5 Repetir una corrida y compararla con la original

```powershell
.venv\Scripts\python.exe -m semaforo reproduce --run-id <run_id>
```

Tiene que decir `equivalent`. Compara las entradas y las salidas completas de SUMO, pero no las horas.

### 2.6 Comprobar la base

```powershell
.venv\Scripts\python.exe -m semaforo bd verificar
```

- **Qué hace:** solo lee. En esta laptop tarda unos 10 minutos.
- **Qué compara:** la huella de contenido, las reglas instaladas y la referencia de git.
- **Si responde con código 5,** la base difiere de su referencia. Antes de alarmarse, mire la primera línea:
  - **Si dice «0 cambiaron» en los archivos raíz** y las diferencias son solo filas nuevas de lo último que se cargó, falta actualizar la referencia. Siga el paso de abajo.
  - **Si algún archivo raíz cambió,** no cargue nada más y siga la sección 6.

**Después de cada `bd cargar`,** actualice la referencia y guárdela en git. Si no, la próxima verificación dará código 5 aunque todo esté bien. Esto pasó el 2026-12-01: se cargó la prueba final de DEV26 y no se actualizó la referencia.

```powershell
.venv\Scripts\python.exe -m semaforo bd verificar --huellas docs\bd\huellas.json
git add docs\bd\huellas.json
git commit -m "chore(bd): huellas de la base después de <qué se cargó>"
```

---

## 3. Si una corrida se corta (apagón, cierre forzado)

**No hay que hacer nada a mano.** Probado: se cortó una simulación a la fuerza a los 4 segundos. Esto es lo que ocurre:

1. La corrida queda a medias en `datos\ejecuciones\.tmp-xxxxxxxx`. **Nunca se publica como corrida buena.**
2. La próxima vez que se lanza cualquier simulación, el sistema la detecta, la mueve a `datos\ejecuciones\.incompletas\<run_id>\` y le escribe `INCOMPLETA.json` con la causa: «el proceso que ejecutaba la corrida terminó sin publicarla». No se borra nada.
3. La salida de esa simulación lo avisa: «Corridas caídas apartadas: …».
4. Si se busca esa corrida (`runs verify --run-id <run_id>`), responde «la ejecución no existe»: nunca cuenta como resultado.

Para repetirla, se lanza de nuevo con las mismas entradas. La evaluación por lotes (`evaluate run`) retoma sola lo que falta, con su bitácora.

---

## 4. Hacer un respaldo de la versión aceptada

Hágalo **antes de cada hito**: congelar un protocolo, una partición o un modelo, o abrir una prueba. También antes de cualquier cambio grande. Son dos pasos, y en esta laptop tardan unos 20 minutos.

### 4.1 Respaldo de la base

```powershell
.venv\Scripts\python.exe -m semaforo bd respaldar --carpeta D:\respaldos\semaforo
```

Deja el archivo `.dump` en `D:\respaldos\semaforo\<versión del esquema>\<fecha>.dump`, con su ficha (`.ficha.json`) y su huella (`.sha256`). El del 2026-12-01 pesa 845 MB.

### 4.2 Respaldo de la versión: código, datos esenciales y entrega

1. Confirme en git todo lo que quiera respaldar. El script se niega si hay cambios sin confirmar en archivos que git sigue.
2. Escriba en un archivo de texto los `run_id` de algunas corridas, uno por línea. Esas se guardan completas, para poder probar la restauración con `reproduce`. Ejemplo: `datos\evidencia\dev30\muestra.txt`, con 22 corridas.
3. Ejecute:

```powershell
.venv\Scripts\python.exe scripts\dev30_respaldo.py --destination D:\respaldos\semaforo\version-aceptada-<fecha> --dump D:\respaldos\semaforo\<versión>\<fecha>.dump --muestra datos\evidencia\dev30\muestra.txt
```

**Qué guarda:** la carpeta nueva lleva un índice, `respaldo.json`, con la huella de cada archivo.

| Parte | Qué lleva |
|---|---|
| `codigo\repositorio.bundle` | El repositorio completo: código, `uv.lock`, actas y huellas de la base |
| `datos\` | `casos\`, `escenarios\` y `derivados\` (caso, escenarios, particiones, protocolos, etiquetas, conjuntos, entrenamientos, paquetes del modelo, selecciones, hitos, consultas, comparaciones, programas y el modelo activo), más las corridas de muestra completas |
| `entrega\` | El paquete ENT4 de la prueba final (DEV27) |
| `base\` | El `.dump` de la base, con su ficha y su huella |

**Qué no guarda, a propósito:**

- `datos\originales\`, donde están los videos;
- las entradas, métricas y salidas de las 26 mil corridas de desarrollo, unos 110 GB que se regeneran simulando;
- `evidencia\` y `reportes\`.

El del 2026-12-01 tiene 45 686 archivos, pesa 1,8 GB y tardó 7 minutos.

**Guarde una copia fuera de la laptop**, en un disco externo o una nube personal con cifrado. Si se pierden la laptop y la copia, se pierde todo lo que no está en GitHub.

---

## 5. Restaurar en una carpeta limpia (u otra laptop)

En una laptop nueva, primero instale los programas con [instalacion-en-otra-laptop.md](instalacion-en-otra-laptop.md), secciones 1 y 2.

### 5.1 Restaurar los archivos

Basta un Python 3.12 cualquiera, porque el script solo usa la biblioteca estándar. Si no tiene el proyecto, el script también está dentro del respaldo, en el repositorio (`git clone` del `.bundle`).

```powershell
python <proyecto>\scripts\dev30_restaurar.py --respaldo D:\respaldos\semaforo\version-aceptada-<fecha> --destino <carpeta nueva>
```

Primero comprueba **todo** el respaldo contra `respaldo.json`:

- si sobra, falta o cambió un solo archivo, no restaura nada (probado);
- solo admite de más el comprobante que deja `bd probar-respaldo` junto al `.dump`, y avisa que lo vio;
- si el destino ya existe, tampoco.

Después clona el código en el commit del respaldo y copia los datos y la entrega, comprobando cada huella. Tardó 5 minutos.

### 5.2 Crear el entorno de Python

```powershell
cd <carpeta nueva>\estimador-tiempos-semaforicos
uv sync --frozen
```

Tarda unos 15 segundos si las librerías ya están en el caché de uv. Si no, necesita internet.

### 5.3 Comprobar que lo restaurado es equivalente

Ejecute estos pasos en orden. Cada uno tiene que dar lo indicado.

| Paso | Comando | Debe dar |
|---|---|---|
| 1 | `.venv\Scripts\python.exe -m semaforo doctor` | «Diagnóstico todo bien» |
| 2 | `.venv\Scripts\python.exe -m semaforo export verify --package entregas\ENT4-DEV26-sintetico\comparacion` (y lo mismo con `congelamientos`) | «Paquete íntegro» |
| 3 | `.venv\Scripts\python.exe scripts\dev27_replica.py consultas` | «distintas en esta pasada: 0» (66 consultas con el mismo plan) |
| 4 | `.venv\Scripts\python.exe -m semaforo reproduce --run-id <run_id>`, por cada corrida de la muestra | `equivalent` en todas (22 de 22) |
| 5 | `.venv\Scripts\python.exe -m semaforo bd probar-respaldo --respaldo <respaldo>\base\<fecha>.dump` | «restauración exitosa, contenido coincide». Lo restaura en una base temporal, compara la huella y la borra. Tardó unos 15 minutos |

### 5.4 Poner la base en marcha en una laptop nueva

En una laptop nueva no hay base. Hay dos caminos:

- **Recomendado, desde los archivos:**
  1. `bd iniciar`;
  2. `bd cargar`;
  3. `bd verificar`.

  Siga la sección 5 del manual de instalación. Si se respaldó solo lo esencial, las corridas de desarrollo no estarán. La base tendrá lo que haya en `datos\`, y `bd verificar` mostrará diferencias de conteo frente a la referencia. Es esperable, y hay que dejarlo escrito en un acta.
- **Desde el `.dump`:** con `pg_restore` sobre una base vacía creada por `bd iniciar`. Este camino **no se ha probado completo**: solo se probó la restauración en una base temporal (paso 5). Si se usa, compruebe después con `bd verificar` que la huella de contenido coincida con la de la ficha.

---

## 6. Problemas frecuentes

| Síntoma | Qué significa | Qué hacer |
|---|---|---|
| `doctor` marca SUMO «mal» | No encuentra SUMO 1.27.1 | Revise `SUMO_HOME` (manual de instalación, 2.5) |
| `HASH_MISMATCH` al leer algo | Un archivo cambió después de publicarse | No lo use. Recupere la versión del respaldo y averigüe qué lo cambió |
| `MODEL_INCOMPATIBLE` al activar o consultar | El paquete es de otro caso o de otras reglas | Elija un paquete hecho con el caso vigente |
| `RUN_EXISTS` | Ya existe una consulta, carpeta o paquete con ese nombre | Use un `request_id` o un destino nuevo. Nunca se sobrescribe |
| `SIM_TIMEOUT` | La simulación pasó el tiempo máximo | Revise la memoria libre; reintente con `--retry-of` |
| «Corridas caídas apartadas» | Se cortó una corrida anterior | Nada: quedó apartada (sección 3) |
| `bd verificar` con código 5 | La base no coincide con su referencia | No cargue más. Compare con los archivos y regenérela con `bd reconstruir`, siguiendo el documento 03. Los archivos mandan |
| La restauración dice «cambió un archivo» | El respaldo está dañado o alterado | Use otra copia del respaldo. No fuerce la restauración |

---

## 7. Lo que este manual no cubre

- **La recolección de datos reales** (aforos y videos): ver [aforos-de-campo.md](aforos-de-campo.md).
- **Volver a hacer la prueba final:** requiere un experimento nuevo, con sus hitos y su acta. Ver las actas de DEV26.
- **Restaurar la base real desde el `.dump`:** sin probar (sección 5.4).

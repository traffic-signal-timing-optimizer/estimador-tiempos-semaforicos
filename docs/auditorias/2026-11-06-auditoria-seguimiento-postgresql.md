# Auditoría de seguimiento del proyecto y de PostgreSQL

**Fecha de corte:** 6 de noviembre de 2026, Lima. **Versión:** `d66b723` (`main`), más seis archivos de F4 en desarrollo. **Comparación:** auditoría del 4 de noviembre, en `4aafd86`.

## 1. Dictamen

**Conformidad parcial.** PostgreSQL es un consolidado de evidencia adecuado para el propósito aprobado por el PO. El diseño conserva los archivos con manifiesto como respaldo y deja la preparación, la simulación, la búsqueda y el estimador fuera de la dependencia de la base. El esquema y el cargador de F3 ya existen, y los archivos de las 130 corridas medibles están preparados. **F4 sigue en curso.** El estado de carga de la base en uso y la aceptación de QA33 y QA35 quedan pendientes de verificación.

Antes de dar por conciliada la primera carga, hay que corregir un resultado falso positivo confirmado: `bd conciliar` declara coincidencia si la base está vacía. Antes de cargar escenarios de prueba reales o alimentar el panel, hay que cerrar las vías de acceso a información de prueba por tablas auxiliares y exigir que los hitos correspondan al mismo protocolo, partición y modelo. No se observó una fuga efectiva de datos de prueba durante esta auditoría.

En archivos se verificaron **421 carpetas íntegras, 0 alteradas y 3 con formato histórico no reconocido**. Las 130 métricas publicadas enlazan con sus corridas. El recálculo independiente de la demora y la verificación de censura no encontraron discrepancias en esas 130.

## 2. Alcance y trazabilidad

Se revisaron el desarrollo acumulado, los cambios desde la auditoría anterior, las decisiones y actas de DEV15 y DEV31, el plan de DEV16, el diseño técnico, el esquema SQL, el cargador, los permisos, las pruebas y los artefactos de simulación. El análisis cubre desarrollo, arquitectura, QA, seguridad, datos y reproducibilidad. La inspección detallada se concentró en los cambios y sus puntos de integración.

- `HEAD` era `d66b7234f841b4749a3e9d1b7e7242de2847239c`. La referencia **local** `origin/main` era `1aed08f`, nueve commits detrás. No se consultó el remoto.
- F4 tenía cambios en `app/bd_commands.py`, `cli/main.py`, `bd/conciliacion.py`, `bd/metricas.py` y dos archivos de pruebas. Sus huellas coincidieron al inicio y al final de la inspección de código.
- Se verificó la evidencia en archivos. No se abrió una sesión en PostgreSQL ni se ejecutaron cargas, consultas, restauraciones, pruebas de integración ni simulaciones nuevas. La suite completa escribe archivos y las pruebas de base crean bases temporales. Los resultados de esa suite se citan como evidencia del acta de F3.
- El esquema técnico anterior aún dice «almacenamiento por archivos y no una base de datos relacional» (documento 01, línea 242). El PO aprobó el nuevo alcance y difirió su incorporación formal a F7, con actualización de Word y tesis en F8. La divergencia es conocida y temporal. Los contratos actuales aún cubren HU01–HU14 y QA01–QA31.
- Este informe fue el único archivo escrito por la auditoría. Los resultados de las comprobaciones se registran aquí.

## 3. Estado del desarrollo

| Área | Estado en el corte | Evidencia y alcance |
|---|---|---|
| DEV00–DEV03, DEV05–DEV14 y DEV19 | Cerrados según actas | Recepción, caso, preparación, ejecución, trazabilidad, vistas, particiones, factibilidad, búsqueda y evaluación. Se contrastaron los artefactos publicados y las enmiendas posteriores a la primera auditoría. |
| DEV04 | Implementación sintética sin cierre separado | Persiste A08. El cierre técnico y la validación de aforos reales son hitos distintos. |
| DEV15 | Cerrado | Plan vigente y Webster publicados. Sensibilidad y control con SUMO registrados. Validación por especialista (DEC08) pendiente. |
| DEV16–DEV18 y DEV20–DEV30 | Pendientes | DEV16 tiene plan y queda detrás de DEV31. En aprendizaje hay particiones y controles de acceso, y el paquete de estimación aún está en su estructura inicial. Sin corpus principal ni modelo entrenado en el almacén inspeccionado. |
| DEV31 F0–F3 | Diseño, esquema y cargador aprobados según actas y bitácora | 56 tablas en siete esquemas, incluido el de vistas. PostgreSQL 17.9 e instalación consignados en el acta de F3. |
| DEV31 F4 | En curso | Código de publicación y conciliación en el árbol de trabajo, 130 métricas publicadas en disco. Estado de carga, conciliación completa y cegado con datos de prueba por comprobar. |
| DEV31 F5–F8 | Pendientes por plan | Panel estático, ensayos y cierre técnico, regularización de documentos y actualización de tesis. Su ausencia es coherente con el orden aprobado. |

La arquitectura conecta las capas de aplicación y CLI con `bd`. En el código inspeccionado, los módulos de cálculo no importan la base. Las tablas consolidan procedencia, entradas, corridas, resultados, consultas e hitos. El FCD queda como archivo enlazado y las colas agregadas por acceso y tiempo tienen filas consultables. Las 56 tablas representan el alcance del diseño, incluidas fuentes futuras como entrenamiento y evaluación final. Su existencia no acredita que esas tareas ya produzcan datos.

## 4. Verificación de código y pruebas

| Verificación | Evidencia de este corte |
|---|---|
| `ruff check --no-cache .` | Sin observaciones. |
| `ruff format --check --no-cache .` | 460 archivos ya formateados. |
| `git diff --check` | Sin observaciones. |
| `scripts/bd_esquema.py --comprobar` | 56 tablas aprobadas, 0 propuestas, 871 columnas y 112 relaciones de dominio. Diccionario y SQL generado al día. El acta registra además 109 vínculos comunes de procedencia y carga. |
| `tools/contracts/validar_paquete.py` | 43/43 comprobaciones, ninguna omitida. El validador conserva el alcance anterior a HU15. |
| `bd conciliar` con conexión simulada sin filas | Se ejecutó el código real, con el almacén de archivos actual, en ambos modos de recálculo. Dio `status=equal`, 0 archivos, 0 corridas y 0 diferencias. Ver B01. |
| Suite completa, tipos, mutaciones y dependencias | **Acta F3:** 5 299 pruebas aprobadas y 1 omitida, tipos sin errores, 23/23 mutaciones detectadas y consulta de dependencias sin vulnerabilidades conocidas reportadas. La auditoría no repitió esos resultados ni los atribuye a F4. |

Las pruebas de F4 revisadas cubren publicación faltante, selección de protocolo, igualdad sobre cuatro corridas cargadas y cambios deliberados de archivo o de umbral. Falta el caso de base vacía o parcialmente cargada. Las de F3 cubren acceso directo a entidades protegidas, roles, integridad, recarga, respaldo y restauración. El caso de cegado inspeccionado comprueba el ocultamiento de las filas de negocio y consulta explícitamente la vista que lista los escenarios cegados. Esa vista y las demás tablas auxiliares deben entrar en el alcance de QA35.

## 5. Datos, simulaciones y resultados

### 5.1 Inventario e integridad

| Familia publicada | Carpetas |
|---|---:|
| Corridas | 133 |
| Métricas | 130 |
| Entradas preparadas | 129 |
| Programas derivados | 22 |
| Recepciones | 5 |
| Copias de originales | 3 |
| Etiquetas | 1 |
| Comparadores | 1 |
| **Total** | **424** |

La comprobación con `verify_workspace` encontró 421 íntegras, 3 desconocidas, 0 alteradas, 0 incompletas y 0 temporales. Las tres desconocidas siguen siendo `derivados/recepcion/f3-pruebas`, `derivados/recepcion/f4-pruebas` y `originales/sumo/R0-provisional`. La comprobación cubre coherencia con manifiestos locales. No constituye una certificación externa del origen de los archivos.

Las 133 corridas declaran SUMO 1.27.1 y estado de proceso `succeeded`. La clasificación es **102 del piloto, 28 de diagnóstico y 3 de DEV00** sin las entradas preparadas requeridas. Las 130 con métricas tienen FCD histórica sin comprimir y las tres de DEV00 no tienen FCD. La compresión de F2 aplica a corridas nuevas. La reducción de 39,0 a 0,93 MiB se observó en el ensayo citado en F2.

Se verificaron **130/130 vínculos** de las métricas con el manifiesto, la semilla y el escenario de la corrida, y el protocolo de búsqueda cuando corresponde. No hay métricas huérfanas. Todas declaran `case_origin=field`, `demand_origin=synthetic` y `evidence_origin=synthetic`. Los tres protocolos disponibles están en borrador:

| Corridas con métricas | Protocolo | Alcance de la zona |
|---|---|---|
| 102 del piloto | `CASO001_DEV14_PILOTO` | 21 calles, 58 carriles |
| 14 de diagnóstico | `CASO001_DEV19_BORRADOR` | 7 calles, 15 carriles |
| 14 de diagnóstico | `CASO001_DEV19_BORRADOR_APROXIMACION` | 21 calles, 58 carriles |

Los diagnósticos de zona amplia y el piloto pueden compartir zona sin compartir protocolo. La explotación debe conservar esta distinción. El identificador de protocolo y el estado de cohorte deben acompañar los filtros y los denominadores de las comparaciones.

### 5.2 Piloto DEV14 y DEV19

- **Piloto DEV14:** 21 candidatos, 102 corridas, 50 limpias bajo la regla histórica y etiqueta `no_reference`, motivo `no_eligible_finalist`. Hubo 36 corridas con teletransportes, 32 con cohorte incompleta y 13 con choques. Los motivos pueden coincidir en la misma corrida. El verificador versionado validó 102 entradas y 102 corridas contra la bitácora. La identidad reexpresada es `search-67fe2aeaddf3b9c6`. No se usó su opción de recálculo de FCD.
- **Cruce de la traza con las métricas nuevas:** teletransportes y choques coinciden en 102/102. Demora, cola y detenciones coinciden en las 50 corridas cuya traza publica esos valores. Las otras mantienen su exclusión histórica. Una cola completa puede coexistir con detenciones censuradas cuando quedan vehículos de la cohorte sin terminar.
- **Recálculo independiente en esta auditoría:** se leyeron `inputs/cohorte.csv` y `outputs/tripinfo.xml`, se cruzaron identificadores y se recalculó `timeLoss + departDelay` para cohortes completas. Coincidieron los conteos de solicitados y terminados, las 98 demoras completas y los 32 estados censurados sin media completa. Para comparar demoras se usó una tolerancia absoluta de 10⁻⁹ s y relativa de 10⁻¹². El recálculo no incluyó las cotas de censura. La demora mide el recorrido modelado, que incluye la demora de salida.
- **DEV19:** las métricas nuevas de las 13 semillas 100–112 coinciden con el cálculo independiente archivado en la auditoría previa. Los promedios para todas son **161,1334 s/veh, 121,3972 vehículos y 1,3964 detenciones/veh**. Para las seis sin teletransportes ni choques son **103,7709 s/veh, 89,1239 vehículos y 1,1836 detenciones/veh**. Se contrastó la evidencia existente. No se repitió el cálculo independiente de cola y detenciones desde FCD en este corte.

### 5.3 Comparadores DEV15

El comparador publicado para ESC-SINT-001 registra el plan vigente con ciclo de 206 s y Webster base a 1 800 veh/h/carril como `not_applicable`. En la sensibilidad del acta F5, Webster resultó aplicable en 1 de 30 combinaciones de escenario y saturación. En ESC-SINT-001 a 1 500 veh/h/carril, el plan 108/26/25/6 suma 189 s de ciclo con los tramos fijos. El control histórico de SUMO tuvo una semilla limpia de tres, con 57,9 s/veh. Ese control comprueba ejecución, con cobertura insuficiente para estimar una ventaja frente al vigente. Los parámetros siguen provisionales hasta DEC08.

## 6. Estado de la auditoría anterior

| ID | Estado de seguimiento | Evidencia |
|---|---|---|
| A01 | Corregido en código. Vínculos del piloto verificados ahora. | `de2ca6e`, identidad 2.0.0, rechazo de bitácora antigua al reanudar y comprobación del archivo histórico con el verificador. |
| A02 | Corrección y regresiones registradas. | `c40d853`, el carril sin flujo conserva su mínimo y el plan se valida. Pruebas y ejemplo en el acta DEV15 F4. |
| A03 | Corregido. Verificado en 130 métricas y los comparadores publicados. | `b8a02c6`, campos de caso, demanda y evidencia separados. |
| A04 | Corregido en la regla. | `ee61d01`, excepción específica de `docs/presentaciones/` para la comprobación de archivos ignorados. |
| A05 | Corregido documentalmente. | `ee2da8e`, direcciones de Frutales y orden del modelo sintético en actas enmendados. |
| A06 | Parcialmente cerrado. | `scripts/piloto_dev14.py` y guiones de DEV14/DEV15 versionados. El acta documenta la réplica 102/102. Siguen faltando guiones históricos de DEV01–DEV13 y DEV19 y los guiones de daño de F3 se citan en una carpeta de sesión. |
| A07 | Pendiente con fase prevista. | ADR01–ADR08 siguen como propuestas en el índice. DEC09 y ADR12 se regularizan en F7. |
| A08 | Pendiente. | No se encontró cierre separado de DEV04 en las actas. |

## 7. Hallazgos y riesgos del corte

**Alta** indica riesgo directo para la integridad del consolidado o el cegado científico. **Media** indica un fallo localizado, exposición condicionada o un límite de la verificación. La dificultad es una estimación de corrección y prueba. Se distingue lo reproducido en memoria, lo deducido del código y los límites ya registrados por el equipo.

### B01. La conciliación puede aprobar una base vacía o incompleta

**Criticidad alta. Dificultad media. Confirmado en memoria.** `reconcile` parte de los archivos y corridas que la base ya conoce. Las comprobaciones de conteos y métricas iteran esa lista. Si no hay filas, el resultado observado es `equal` con 0 corridas aun cuando el origen contiene 133. La CLI lo presenta como coincidencia y su código de salida es 0. Una corrida omitida tampoco entra en las comprobaciones. `bd cargar` puede además salir con 0 si hay unidades pendientes sin rechazos.

**Impacto:** QA33 y un panel podrían aceptar un consolidado incompleto, con denominadores y cobertura incorrectos. Los tres casos históricos no cargables deben seguir visibles con su motivo.

**Aceptación:** comparar los IDs en ambos sentidos con un inventario independiente de archivos, informar faltantes y sobrantes y contabilizar aparte las exclusiones justificadas. Probar base vacía, una corrida omitida, ausencia de métricas y el conjunto real 102 + 28 + 3 históricas. Para emitir una afirmación de igualdad de detalle, comprobar además el contenido por clave: contar filas de cola y sumar la ventana no detecta valores intercambiados entre dos instantes.

**Evidencia:** `src/semaforo/bd/conciliacion.py:91,127,160,197,243`, `src/semaforo/app/bd_commands.py:84`, `tests/integration/test_bd_conciliacion_sumo.py`.

### B02. El rol de lectura conserva vías para ver información de la prueba

**Criticidad alta. Dificultad alta. Confirmado por inspección de permisos y SQL.** El rol `semaforo_lectura` tiene `SELECT` sobre todas las tablas y vistas de los esquemas del proyecto. Se aplican políticas por fila a 22 tablas. La vista `control.escenarios_cegados` y `experimento.asignaciones` exponen identificadores y asignaciones. `simulacion.planes`, `simulacion.plan_tramos` y `control.artefactos` quedan fuera de esas políticas. Cuando un plan se origina en una corrida o traza reservada, se pueden consultar sus duraciones y enlazar con la ruta del artefacto de origen. En `evaluacion.diferencias`, la política exige visibilidad de la comparación A y omite la de B.

**Impacto:** el lector podría identificar casos de prueba, inspeccionar planes exclusivos o inferir resultados a partir de tablas auxiliares antes del hito. Este análisis corresponde al SQL revisado. No se inspeccionaron filas de una prueba real.

**Aceptación:** limitar la superficie de lectura y aplicar el cegado a datos y relaciones derivadas. Con dos escenarios de prueba y uno visible, comprobar tablas base, vistas, uniones, rutas, planes compartidos o exclusivos, diferencias y futuras exportaciones desde el rol que usará el panel. Antes de abrir, ninguna consulta autorizada debe revelar información reservada. Después, debe aparecer solo la evidencia liberada.

**Evidencia:** `src/semaforo/bd/sql/03_seguridad.sql:119,180,191`, `src/semaforo/bd/sql/02_reglas.sql:23`, `src/semaforo/bd/sql/01_tablas.sql:63,784,899,919` y `tests/integration/test_bd_reglas.py:309`.

### B03. Los hitos permiten combinar elementos congelados de experimentos distintos

**Criticidad alta. Dificultad media-alta. Deducido del SQL.** Para congelar un modelo se exige su partición congelada y la existencia de algún protocolo congelado. Al abrir una prueba, el disparador exige que existan hitos para el modelo, protocolo y partición que declara el experimento. La relación entre esas tres piezas no se exige conjuntamente. Las claves del experimento son independientes. Por ejemplo, el modelo congelado con P1 se puede referenciar desde un experimento de P2 si P2 y el protocolo también tienen sus hitos.

**Impacto:** el registro puede aparentar una secuencia válida de congelación y apertura sin acreditar que el modelo, la partición y el protocolo pertenezcan a la misma evaluación.

**Aceptación:** exigir y registrar el vínculo exacto y su orden antes de abrir. Probar un modelo con una partición distinta, un protocolo ajeno que ya esté congelado y una apertura válida. Acordar cómo se libera una partición cuando se comparte entre experimentos, dado que el filtro actual abre por partición.

**Evidencia:** `src/semaforo/bd/sql/02_reglas.sql:13,80–131` y `src/semaforo/bd/sql/01_tablas.sql:2439–2441`.

### B04. La medición cargada y el protocolo de la búsqueda pueden divergir

**Criticidad media. Dificultad media. Deducido del código.** El cargador comprueba el vínculo del manifiesto, el escenario y la semilla. Para una corrida de búsqueda, fija el protocolo de la corrida desde la traza. El protocolo de las métricas viene de otro archivo y tiene su propia referencia. No hay un cotejo entre ambos para las corridas de búsqueda. `bd conciliar` recalcula con el protocolo de las métricas almacenadas, por lo que podría confirmar cifras que corresponden a un protocolo distinto del declarado por la búsqueda. El manifiesto de métricas guarda el ID del protocolo y el archivo de métricas añade su estado. Ninguno guarda la huella del protocolo.

**Impacto:** cambiar umbrales o usar el protocolo equivocado puede producir cifras consistentes internamente y atribuidas al experimento incorrecto. En los archivos revisados los 102 protocolos del piloto sí coinciden.

**Aceptación:** fijar la huella de la versión del protocolo y comprobarla al cargar y conciliar. Rechazar la discrepancia en búsqueda, finalistas y etapa final. Mantener explícita la posibilidad de medir un diagnóstico con un protocolo documentado aparte.

**Evidencia:** `src/semaforo/bd/carga/corridas.py:568,785,849`, `src/semaforo/bd/conciliacion.py:146`, `src/semaforo/evaluacion/published_metrics.py:58` y `src/semaforo/bd/sql/01_tablas.sql:2335,2343`.

### B05. El recálculo de F4 aún depende de escenarios escritos a mano

**Criticidad media. Dificultad media. Deducido del código de F4.** `load_context` indexa escenarios de `datos/escenarios`. El cargador también acepta conjuntos generados publicados en `datos/derivados/escenarios`. Cuando falta en ese índice un escenario cargado por el segundo camino, el recálculo de conciliación puede terminar con un `KeyError`. La publicación también confía en que una carpeta de métricas existente ya está lista y parte de las lecturas se hace fuera del manejo de errores por corrida.

**Impacto:** el flujo actual cubre el escenario manual del piloto, pero podría interrumpir una conciliación del corpus sintético posterior. Un manifiesto ilegible podría detener el lote o dejar una publicación incompleta contada como existente.

**Aceptación:** resolver escenarios desde las mismas fuentes verificadas que usa el cargador. Probar escenario generado, carpeta de métricas incompleta, protocolo ausente y manifiesto inválido, con resultado explícito por corrida y un resumen de qué quedó sin verificar.

**Evidencia:** `src/semaforo/bd/metricas.py:108–136,184–215`, `src/semaforo/bd/conciliacion.py:146–155,232–239` y `src/semaforo/bd/carga/motor.py` (carga de conjuntos de escenarios).

### B06. La huella en Git todavía no se usa como referencia de verificación

**Criticidad media. Dificultad media. Deducido del código y del estado de F4.** `bd verificar --huellas` escribe las huellas del contenido actual. La ruta ordinaria compara los archivos con el catálogo de la propia base y solo confronta otra base si se pide regeneración. No lee una huella previamente aprobada. El archivo previsto `docs/bd/huellas.json` aún no estaba presente en el corte. Su publicación es parte del flujo pendiente de F4.

**Impacto:** regenerar demuestra consistencia con el origen disponible, pero una alteración consistente en base y archivos podría pasar si nunca se compara con el hito anterior. Las lecturas de conciliación usan transacciones separadas en modo autocommit, de modo que una carga concurrente puede producir un cotejo sobre estados distintos.

**Aceptación:** comparar con un archivo de huellas identificado por commit y registrar el alcance y el esquema que cubre. Emitir el veredicto sobre un corte estable, por ejemplo con una sola instantánea de lectura y una carga cerrada identificada. Probar alteración en ambos lados y una carga concurrente.

**Evidencia:** `src/semaforo/app/bd_commands.py:128–196`, `src/semaforo/bd/verificacion.py:64,114,140,156` y `src/semaforo/bd/conciliacion.py:215`.

### B07. PostgreSQL escucha fuera de la interfaz local

**Criticidad media. Dificultad técnica baja, con coordinación operativa. Confirmado en el equipo.** El servicio `postgresql-x64-17` está activo y `netstat` mostró `0.0.0.0:5432` en escucha. El PO aceptó temporalmente esa configuración para su red cerrada. No se verificó accesibilidad desde otro equipo, el firewall ni las reglas efectivas de autenticación.

**Impacto:** la condición de QA34 de aceptar conexiones solo desde la laptop sigue sin demostrarse. La exposición efectiva depende de la red, el firewall y las reglas del servicio, que también aloja otras bases.

**Aceptación:** cerrar QA34 con evidencia de acceso y aislamiento, o registrar formalmente la excepción y su alcance con el PO. El acta de F3 ya conserva la decisión actual.

**Evidencia:** inspección local del servicio y sockets y `docs/actas/2026-11-06-dev31-f3-postgresql-y-cargador.md`.

### B08. Parte de la información por acceso queda fuera de la tabla resumida

**Criticidad media. Dificultad media. Conocido en F3, confirmado por código.** El cargador crea `resultados_acceso` a partir de los accesos con vehículos en la cohorte. Tres accesos de zona identificados en F3 aportan cola y quedan solo en `cola_segundo`. Comparar el conteo de filas contra `cohort.by_access` valida esa selección, sin comprobar cobertura de todos los accesos medidos.

**Impacto:** un panel que use solo la tabla resumida puede omitir colas reales de la simulación o tratar un acceso medido como ausente. La tabla de detalle conserva la información para calcularlas.

**Aceptación:** definir en el esquema cómo representar un acceso con cola y sin cohorte. Cotejar el panel con el conjunto de accesos medidos y distinguir dato ausente de cero. Resolver antes de publicar indicadores por acceso.

**Evidencia:** `src/semaforo/bd/carga/corridas.py:462–520`, `src/semaforo/bd/conciliacion.py:174–194` y acta F3, hallazgo 3.

## 8. Criterios de cierre por fase

| Criterio | Estado a la fecha | Evidencia pendiente |
|---|---|---|
| QA32. Integridad de la carga y recarga sin duplicar | Ensayado en F3, con bases temporales. | Cotejar el resultado del lote real de F4 y enumerar conflictos, pendientes y exclusiones. |
| QA33. Conciliación | En desarrollo. | Resolver B01 y mostrar cobertura de los 133 manifiestos, los 130 cargables con métricas y las tres exclusiones. Registrar el detalle que se compara y la versión de los archivos. |
| QA34. Seguridad | Parcial. F3 registra las pruebas de roles y solo agregar. | Cerrar o formalizar B07. Los disparadores rechazan cambios de filas en el uso normal. El administrador propietario sigue siendo un rol de confianza con capacidad de cambiar el esquema. |
| QA35. Cegado | Controles y pruebas parciales en F3. | Cerrar B02 y B03 y probar todas las superficies que usarán desarrollo y panel antes y después de abrir. |
| QA36. Regeneración y restauración | Ensayo satisfactorio según el acta de F3. | Repetir sobre el consolidado cerrado y comprobar su huella de referencia (B06). |
| QA37. Panel comprensible | Previsto en F5. | Revisión manual cuando exista el panel, incluidas procedencia, cobertura, denominadores y ausencia de datos. |

El acta de F3 registra **196 s** para cargar 102 corridas del piloto y **5 s** para recargar sin duplicar. El ensayo incluyó 181 560 vehículos y 1 499 400 filas de cola. A ese volumen por corrida, la proyección de 4 692 corridas de DEV16 se acerca a 69 millones de filas de cola. El tiempo y tamaño del lote futuro siguen siendo estimaciones. F4/F6 deben medir carga, consulta, tamaño con índices y recálculo en un corte representativo antes de extrapolar al corpus.

DEC06 tiene una decisión registrada del PO a favor de la regla C. El código de selección inspeccionado aún publica `selection-1.0.0` con elegibilidad estricta. Antes de fabricar etiquetas para DEV16 se necesita implementar y versionar la regla aprobada, fijar los denominadores y el manejo de corridas censuradas y verificarlo sobre el lote inicial. La etiqueta histórica `no_reference` se conserva como evidencia de su protocolo. La validación de aforos y de SUMO, la zona de Javier Prado, DEC07 y la validación de Webster siguen condicionando lo que la tesis puede afirmar sobre el caso.

**Prioridad:** cerrar B01 antes de aceptar la conciliación F4. Cerrar B02 y B03 antes de usar una partición final y B04 antes de reutilizar métricas para entrenamiento. Resolver B05–B08 en sus fases de carga, ensayos y panel, y regularizar el alcance en F7/F8.

## 9. Fuentes principales

- Auditoría del 4 de noviembre y evidencia de recálculo en `docs/auditorias/` y `datos/reportes/auditoria/2026-11-03/`.
- `docs/actas/2026-11-05-plan-base-de-datos.md`, sección 13, actas DEV31 F0–F3 y bitácora local del 5 y 6 de noviembre.
- `docs/bd/esquema.toml`, `docs/bd/diccionario.md`, `src/semaforo/bd/sql/` y pruebas de BD en `tests/integration/`, `tests/unit/` y `tests/security/`.
- Actas de cierre DEV14, DEV15 y DEV19, enmiendas A01 y A03/A06, y acta de control DEV15 F5.
- `datos/ejecuciones/`, `datos/derivados/metricas/`, `datos/derivados/referencias/`, `datos/derivados/comparadores/` y bitácora archivada del piloto.


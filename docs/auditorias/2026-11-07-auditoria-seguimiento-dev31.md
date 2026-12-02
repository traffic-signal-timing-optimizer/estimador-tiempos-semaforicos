# Auditoría de seguimiento de DEV31 y del proyecto

**Fecha de corte:** 7 de noviembre de 2026, Lima. **Versión auditada:** `7bd748b616bc35d606a20b28899752058f0ffcfe` en `main`. La referencia local `origin/main` apuntaba al mismo commit. **Referencia anterior:** auditoría del 6 de noviembre, realizada durante el desarrollo de F4.

## 1. Dictamen

**Conformidad parcial.** F4 está aprobada por el PO. La base activa coincide con el consolidado publicado para el lote actual. Contiene las **130 corridas con métricas** y registra aparte las **3 corridas históricas de DEV00** sin escenario ni entradas preparadas. La nueva representación de las colas conserva **1 911 000 valores** en **910 arreglos** y la vista de consulta devuelve los mismos 1 911 000 pasos.

El resultado favorable para el lote actual convive con tres hallazgos de criticidad alta del informe anterior. El comando de conciliación todavía puede aprobar una base vacía (B01), el rol de lectura conserva acceso a datos auxiliares que podrían revelar información de la prueba final (B02) y los hitos todavía admiten combinar elementos congelados de experimentos distintos (B03). F5, el panel estático, sigue pendiente.

## 2. Alcance y método

Se contrastaron los dos commits posteriores al corte anterior, `51d5b02` (carga F4) y `7bd748b` (arreglos por acceso), las actas, la bitácora, los contratos, el SQL, el código, las pruebas y los archivos de simulación. Para la base activa se usaron los roles de carga y de lectura en transacciones de **solo lectura**, con el nombre de base `semaforo` explícito. Se comprobó el rol, la base y el modo de transacción antes de cada inspección. La auditoría compara un corte de datos existente y no reproduce una restauración ni lanza nuevas simulaciones.

### Comprobaciones ejecutadas

| Comprobación | Resultado |
|---|---|
| Git, Ruff y formato | Sin diferencias de código en el árbol. `git diff --check` y Ruff limpios. 463 archivos formateados. |
| Esquema y contratos | 56 tablas, 871 columnas, 113 relaciones de dominio. Diccionario y SQL generado al día. 43/43 comprobaciones de contratos, todavía con alcance HU01–HU14 y QA01–QA31. |
| Integridad de archivos | 421 carpetas íntegras, 0 alteradas, 0 incompletas, 0 temporales y 3 desconocidas de formato histórico. |
| Conciliación con base activa | `bd conciliar` con recálculo completo en solo lectura. **2 615 archivos, 130 corridas recalculadas y 0 diferencias**, en 203,2 s. |
| Identidad del consolidado | Versión `sql-d405569d4d1daf46` y huella `545063407b83f6d365647ecba9c14d32844be383de454d75877ae856fcb7d5a7`. Coinciden con Git la versión, la huella de contenido, los conteos por tabla y el catálogo de 268 archivos raíz. |
| Cobertura de carga | 130 IDs de corridas con métricas en disco y en PostgreSQL, sin sobrantes. Tres exclusiones `not_loadable` con motivo registrado y decisión pendiente. |
| Colas | Se compararon las claves corrida/acceso, los tiempos, las marcas de ventana y todos los valores de los 910 arreglos con `metricas.json`, sin diferencias. La vista devuelve 1 911 000 filas con el rol de lectura. |
| Demora independiente | Se cruzaron la cohorte y `tripinfo.xml` en 130 corridas. Coinciden los conteos, las 98 demoras completas y los 32 casos censurados sin media completa. |
| Permisos y red | Se verificaron los permisos reales del rol de lectura sobre tablas auxiliares. El servidor mantiene escucha IPv4 en `0.0.0.0:5432`. |
| Respaldos | Los dos archivos inventariados coinciden con sus SHA-256. Sus catálogos corresponden al esquema anterior con `simulacion.cola_segundo`. |

La suite completa de **5 316 aprobadas y 1 omitida** consta en la bitácora del cambio de almacenamiento. Esta auditoría ejecutó las comprobaciones de la tabla y no repitió la suite, las mutaciones ni la revisión de vulnerabilidades. La regeneración con la misma huella también consta en el acta. La huella de la base en uso se recalculó en este corte.

## 3. Desarrollo, datos y alcance científico

- **DEV31 F4:** aprobada según la bitácora. PostgreSQL consolida los archivos publicados y el cómputo experimental conserva los artefactos como fuente. La base en uso ocupa **137,47 MiB** y la tabla de colas **1,30 MiB** según PostgreSQL. El acta registra 669 MB para el esquema anterior y 137 MB para el actual, una reducción aproximada del 80 %. La vista conserva la forma de consulta, aunque los tiempos del panel con el corpus futuro aún deben medirse.
- **DEV31 F5–F8:** panel, ensayos de cierre, documentación y tesis pendientes según el plan. El documento técnico 01 todavía dice que el almacenamiento es por archivos sin base relacional. El PO aprobó el cambio de alcance y programó su regularización para F7 y F8.
- **DEV00–DEV15 y DEV19:** se mantiene el estado de la auditoría anterior. DEV04 sigue con implementación sintética y sin cierre separado. DEV15 y DEV19 tienen actas de cierre. El comparador publicado mantiene el plan vigente de 206 s y Webster base a 1 800 veh/h/carril como `not_applicable`. El control de Webster con tres semillas sigue siendo diagnóstico.
- **Simulaciones y procedencia:** los 133 manifiestos en disco incluyen 102 corridas del piloto, 28 de diagnóstico y tres históricas excluidas de la base. En las 130 métricas enlazadas, la evidencia es sintética. Los protocolos se distribuyen en 102 del piloto, 14 de DEV19 y 14 de DEV19 con zona ampliada. En el piloto coincidieron teletransportes y choques en 102/102, y demora, cola y detenciones en las 50 corridas limpias que tienen esas cifras en la traza. La etiqueta histórica conserva `no_reference`.
- **DEV16 y etapas siguientes:** el corte no contiene corpus principal ni modelos entrenados. DEC06 está aprobada en la bitácora, y la selección en código sigue identificándose como `selection-1.0.0`, con la regla estricta del piloto. Versionar la regla C y aplicarla al lote autorizado sigue siendo una condición para producir referencias entrenables. Se mantienen las limitaciones de campo, calibración, geometría de Javier Prado, DEC07 y validación de Webster.

Las tres carpetas históricas desconocidas en la verificación de archivos son `derivados/recepcion/f3-pruebas`, `derivados/recepcion/f4-pruebas` y `originales/sumo/R0-provisional`. Son un grupo distinto de las tres corridas excluidas de PostgreSQL. Estas últimas son `20261020T210623Z_simulation_eafaac8e`, `20261020T215129Z_simulation_5da49e3c` y `20261028T031009Z_simulation_f7bdbd72`.

## 4. Seguimiento de hallazgos del 6 de noviembre

| ID | Estado, criticidad y dificultad | Impacto y evidencia de este corte |
|---|---|---|
| **B01. Cobertura de la conciliación** | Abierto. Alta. Media. | Volví a ejecutar el código con una conexión simulada sin filas y los archivos reales. Devolvió `equal`, 0 archivos y 0 corridas en ambos modos. El lote activo sí quedó completo por el cotejo independiente de IDs. Para cerrar el hallazgo, conciliar en ambos sentidos, informar omisiones y distinguir exclusiones registradas. `src/semaforo/bd/conciliacion.py:212–264`. |
| **B02. Cegado por superficies auxiliares** | Abierto. Alta. Alta. | En PostgreSQL, el lector conserva `SELECT` sobre `control.artefactos`, `simulacion.planes` y `simulacion.plan_tramos`, sin políticas por fila en esas tablas. Puede enlazar planes con rutas de artefactos cuando se cargue evidencia reservada. Los nombres de escenarios visibles están documentados como parte del diseño, y la prueba de F4 sobre tablas y vistas seleccionadas sigue siendo evidencia útil. Falta cubrir rutas, duraciones de planes exclusivos y diferencias cuyo lado B esté cegado. No se observó una fuga de una prueba final en uso. `src/semaforo/bd/sql/03_seguridad.sql:181,191`, actas F4 y cola por acceso. |
| **B03. Coherencia de los hitos** | Abierto. Alta. Media-alta. | El disparador sigue exigiendo hitos individuales. No comprueba que la partición del modelo coincida con la del experimento, ni que el protocolo congelado antes del modelo sea el mismo. Sigue siendo posible por el SQL combinar hitos de entidades distintas. Confirmación por revisión, sin insertar hitos. `src/semaforo/bd/sql/02_reglas.sql:80–131`, `src/semaforo/bd/sql/01_tablas.sql` (claves de `evaluacion.experimentos`). |
| **B04. Protocolo de corrida y de métricas** | Abierto. Media. Media. | La base activa tiene **0 discrepancias** de protocolo en las etapas de búsqueda y finalistas. El cargador sigue tomando un protocolo de la traza y otro de las métricas, y no los coteja. Falta ligar ambos a la versión del protocolo. Mantener la separación autorizada para diagnósticos. `src/semaforo/bd/carga/corridas.py:579,796,867`. |
| **B05. Fuentes y errores del recálculo** | Parcial. Media. Media. | F4 ahora informa como diferencia una carpeta de métricas alterada. `load_context` sigue indexando escenarios manuales, mientras el cargador acepta conjuntos publicados. Un escenario generado que falte en ese índice puede abortar la conciliación con `KeyError`. Falta ensayar el recorrido de escenarios generados y errores aislados. `src/semaforo/bd/metricas.py:108–141`, `src/semaforo/bd/conciliacion.py:146,174–188,247–254`. |
| **B06. Uso de la huella de referencia** | Parcial. Media. Media. | `docs/bd/huellas.json` ya está en Git y la auditoría comprobó que coincide con la base. El comando habitual todavía genera la huella o la compara con una regeneración, sin leer una referencia previa. La conciliación usa varias transacciones de lectura. Falta verificar automáticamente contra un commit y definir el corte cuando se carga en paralelo. `src/semaforo/app/bd_commands.py:128–196`, `src/semaforo/bd/conciliacion.py:230`. |
| **B07. Escucha de PostgreSQL** | Riesgo aceptado temporalmente. Media. Baja técnica. | Se mantiene la escucha local observada en todas las interfaces IPv4. El alcance desde otros equipos y las reglas efectivas de red y autenticación quedan por verificar. El requisito de QA34 de limitar el acceso a la laptop sigue bajo la excepción registrada. Acta F3 y `netstat` de este corte. |
| **B08. Cobertura del resumen por acceso** | Abierto, previsto para F7. Media. Media. | La cola de tres accesos sin cohorte está en el arreglo y en la vista, y sigue ausente de `resultados_acceso`. Un panel que consulte solo el resumen puede omitirla. El criterio es representar el acceso medido y separar los valores de cola de las métricas de cohorte ausentes. `src/semaforo/bd/carga/corridas.py:469–521` y acta del 7 de noviembre. |

Los hallazgos A01–A05 conservan el estado de corrección documentado en la auditoría anterior. A06 mantiene pendientes históricos de guiones. A07 (DEC09) y A08 (cierre formal DEV04) siguen pendientes. Ninguno de los dos commits revisados cambia esos puntos.

## 5. Hallazgos nuevos

### B09. Los arreglos de cola tienen control de longitud, pero faltan reglas sobre sus valores

**Criticidad media. Dificultad media. Deducido de código y SQL.** La regla `validar_cola` comprueba longitudes. Una serie de igual longitud con un conteo negativo o un texto en lugar de un entero puede superar esa regla. Un texto incompatible con la conversión de la vista puede romper una consulta. En Python, `QueueSeries` controla longitudes y tipos, pero su lista de enteros tampoco exige conteos no negativos. Además, la conciliación habitual cuenta posiciones y suma el total en ventana. Por ejemplo, intercambiar 2 y 8 vehículos entre dos pasos de la misma ventana conserva ambos agregados. Esta auditoría cotejó todos los arreglos de la base activa y no halló ese problema en sus valores.

**Impacto:** una entrada incoherente puede persistir o una discrepancia temporal puede quedar oculta para QA33. **Criterio:** rechazar conteos inválidos, exigir pasos válidos y cotejar la secuencia por acceso y tiempo contra los archivos. Cubrir con casos de prueba de igual longitud y de igual suma.

**Fuentes:** `src/semaforo/bd/sql/01_tablas.sql:1404`, `src/semaforo/bd/sql/02_reglas.sql:200–221,318–330`, `src/semaforo/evaluacion/metrics.py:73–96` y `src/semaforo/bd/conciliacion.py:160–209`.

### B10. El directorio de respaldo aún contiene copias del esquema anterior

**Criticidad media. Dificultad baja-media. Confirmado por inventario y catálogo.** En el directorio consignado en el acta, `20261106T231427Z.dump` y `20261107T132416Z.dump` superaron su verificación SHA-256. `pg_restore --list` muestra `simulacion.cola_segundo` en ambos. El segundo archivo es el respaldo de F4 que precedió a la reconstrucción, aunque su fecha sea la del nuevo diseño.

**Impacto:** restaurar cualquiera de esos archivos recuperaría la estructura anterior. Los archivos fuente y la regeneración documentada siguen siendo vías de recuperación del estado actual. **Criterio:** generar y ensayar un respaldo de la versión `sql-d405569d4d1daf46` o de la que se apruebe para el cierre. Comparar su huella restaurada con Git y dejar explícita la versión que protege. Esta auditoría leyó catálogos y huellas, sin restaurar.

## 6. Criterios de cierre y fuentes

1. **QA33:** usar la carga comprobada de 130 corridas y las tres exclusiones como caso de control. Resolver B01 y verificar el contenido por paso del nuevo arreglo (B09).
2. **QA35:** cerrar B02 y B03 antes de cargar la partición final o abrir acceso a sus resultados. Validar las consultas efectivas del panel y los datos auxiliares.
3. **QA36:** conservar el cotejo contra Git, la regeneración y un respaldo restaurado de la versión vigente. Separar ambas vías de recuperación en el acta.
4. **QA34 y QA37:** registrar el alcance de red aceptado para el servicio y verificar que el panel muestre procedencia, cobertura, métricas ausentes y accesos sin cohorte.

Fuentes principales del repositorio: `docs/auditorias/2026-11-06-auditoria-seguimiento-postgresql.md`, `docs/actas/2026-11-06-dev31-f4-carga-de-lo-existente.md`, `docs/actas/2026-11-07-dev31-cola-por-acceso.md`, `docs/bd/huellas.json`, `docs/bd/esquema.toml`, SQL y código citados en los hallazgos. Evidencia de datos: manifiestos y salidas en `datos/ejecuciones/`, archivos en `datos/derivados/metricas/`, traza y etiqueta de DEV14 y lecturas de la base activa.

# Informe de auditoría del desarrollo, los datos y las simulaciones

**Fecha:** 4 de noviembre de 2026. **Versión auditada:** `4aafd86` (`main`).
**Solicitante:** Product Owner. **Autor de la revisión:** Codex.

## 1. Dictamen

El proyecto tiene una base técnica funcional y trazable para su etapa de desarrollo sintético. La suite completa se ejecutó durante esta auditoría: **5022 pruebas pasan y 1 se omite** por corresponder a otro sistema operativo. Pasan lint, formato, tipos estrictos y **43/43 comprobaciones de contratos**. La verificación del almacén encuentra **290 carpetas íntegras, ninguna alterada y 3 antiguas sin formato reconocido**.

La auditoría también reproduce **dos defectos funcionales** que la suite actual no detecta: la reanudación de búsquedas puede aceptar resultados de una demanda modificada y Webster falla con una excepción ante un acceso válido con flujo cero. Se confirma además una ambigüedad de procedencia: las métricas de una demanda sintética llevan `origin="field"`, tomado del caso.

**Dictamen: conformidad parcial para la etapa actual.** Conviene corregir estos hallazgos antes de ampliar la generación de etiquetas y publicar evaluaciones. La evidencia disponible acredita funcionamiento y consistencia de cálculos en los casos examinados. No acredita todavía calibración de campo, un modelo entrenado, superioridad del estimador ni seguridad para operación vial. ENT1 tampoco está completa: faltan entrenamiento, empaquetado, consulta y comparación integral.

La auditoría informa hallazgos; su ejecución no cierra DEV pendientes ni cambia reglas experimentales.

| Perspectiva | Conclusión principal |
|---|---|
| Desarrollo Python | Tipos y estilo pasan; se reproducen los defectos A01 y A02 |
| Arquitectura | Límites de SUMO comprobados; falta cubrir todos los insumos en la identidad experimental |
| QA | Suite completa aprobada; faltan regresiones de los casos nuevos y la puerta integrada tiene el conflicto A04 |
| AppSec | Controles de archivos y procesos presentes; consulta de dependencias sin vulnerabilidades conocidas reportadas |
| Datos/ML | Cálculos contrastados y demanda comparable; procedencia ambigua, campo sin validar y modelo aún pendiente |
| Revisión | Cierre condicionado por hallazgos y coherencia documental; sin aprobación externa de tránsito |

## 2. Alcance, método y límites

Se aplicaron las perspectivas de desarrollo Python, arquitectura, QA, seguridad de aplicaciones, datos/ML y revisión. Son seis perspectivas de una misma revisión asistida; no son seis aprobaciones independientes ni una validación de un especialista de tránsito.

El alcance comprende:

1. Requisitos y diseño en `documentacion/documentos/`, contexto vivo, ADR y actas de las tareas implementadas.
2. Inventario de los **111 archivos Python de producción, con 22 257 líneas**, y de las fuentes, pruebas, contratos y configuraciones. Revisión manual concentrada en los caminos de datos, factibilidad, búsqueda, medición, archivos, procesos y publicación; análisis automático del conjunto de fuentes mediante las herramientas del proyecto.
3. Ejecución completa de pruebas unitarias, integración, seguridad y extremo a extremo. Las pruebas de integración incluyen SUMO; no se repitió el piloto científico de 102 corridas ni se alteraron sus resultados.
4. Verificación de las familias publicadas de `datos/`, inventario de las **133 corridas conservadas**, contraste de las 102 del piloto y recálculo independiente de métricas seleccionadas.
5. Consulta de vulnerabilidades conocidas con `pip-audit`, sin instalar ni actualizar paquetes.

La evidencia nueva está en `datos/reportes/auditoria/2026-11-03/`, carpeta local ignorada por Git. El nombre de esa carpeta se conserva; los registros de ejecución y este informe corresponden al 2026-11-04. Se incluye un índice de fuentes con SHA-256, resultados JSON, logs y los guiones usados.

**Límites:** no se leyó el contenido de videos, secretos ni material personal de presentaciones. No se verificó la interfaz de SUMO-GUI, no se efectuaron aforos ni revisión de geometría en campo, no se restauró un respaldo en otro equipo y no se inspeccionó manualmente cada línea de todos los archivos. Los hashes comprueban consistencia con los manifiestos locales; no demuestran por sí solos autenticidad frente a una fuente externa de confianza. No se midió porcentaje de cobertura de código. Las cifras históricas de mutaciones de las actas no se volvieron a ejecutar.

## 3. Estado del desarrollo contrastado

| Tareas | Estado observado | Evidencia y alcance |
|---|---|---|
| DEV00–DEV03 | Cerradas según actas | Recepción, entorno, caso tipado, mapa de red y compilación del programa derivado |
| DEV04 | Implementada con datos sintéticos; sin cierre separado | Importador y normalizador; pruebas de unidades, claves, negativos, ceros y faltantes |
| DEV05–DEV10 | Cerradas según actas | Calidad, preparación y ejecución aislada, trazabilidad, dos vistas HTML y verificación de la base sintética |
| DEV11–DEV12 | Cerradas según actas | Escenarios por familias, demanda materializada, particiones y bloqueo lógico de fuga |
| DEV13 | Cerrada según acta | Reconstrucción temporal, validador, corrección determinista y denominadores de factibilidad |
| DEV14 | Cerrada según acta, con hallazgo A01 de esta auditoría | Búsqueda, selección, publicación de etiquetas y piloto con resultado `no_reference` |
| DEV15 | F0–F3 implementadas; F4–F6 pendientes | Plan vigente y Webster hasta la traducción a duraciones; publicación e integración completa todavía pendientes |
| DEV19 | Cerrada según acta | Cohorte, censura, demora, cola y detenciones; métricas contrastadas en esta auditoría |
| DEV16–DEV18 y DEV20–DEV30 | Pendientes | Entrenamiento, paquete, consulta, evaluación integral, campo, corpus principal y entrega final |

Los 11 paquetes aprobados existen. `aprendizaje` contiene particiones y controles de acceso a los datos, pero no entrenamiento. `estimacion` conserva únicamente la declaración del paquete. No se encontró un modelo entrenado ni un corpus principal publicado. Esto coincide con las tareas todavía pendientes.

La separación entre módulos se comprueba mediante pruebas de estructura: el acceso a SUMO y a procesos hijos de la aplicación permanece en `simulacion`. Los contratos se mantienen en nueve familias. No se identificó en los caminos revisados una consulta de modelo ya implementada que ejecute SUMO: la consulta corresponde a DEV18.

Al iniciar la auditoría, `HEAD` y la referencia **local** `origin/main` coincidían en `4aafd86`, sin commits por delante. No se hizo `fetch` ni comprobación de la cabeza remota. Había una edición previa de `.gitignore` y `.claude/` sin seguimiento. El informe añade su propio archivo; la auditoría no modifica esa edición previa ni crea un commit.

## 4. Pruebas y seguridad verificadas ahora

| Comprobación | Resultado ejecutado |
|---|---|
| `.venv/Scripts/python.exe -B -m pytest -q -p no:cacheprovider` | **5022 pasan, 1 omitida; 325,19 s** |
| Motivo de la única omisión | `tests/unit/test_job.py:24`: prueba aplicable fuera de Windows |
| `ruff check .` | Sin observaciones |
| `ruff format --check .` | 383 archivos ya formateados |
| `pyright` | 0 errores, 0 avisos |
| `tools/contracts/validar_paquete.py` | 43 comprobaciones, ninguna omitida |
| Versión Ruff en lock y pre-commit | Ambas `0.17.1` |
| Regla de archivos ignorados de `check.ps1` | Detecta dos HTML personales ignorados; ver A04 |
| `pip-audit --local --format json` | 49 entradas; ninguna vulnerabilidad conocida reportada; `semaforo` excluido por ser un paquete local no disponible en PyPI |

La suite se ejecutó con Python 3.12.3 en Windows 11. Los registros conservados de las 133 corridas declaran SUMO 1.27.1. Antes de las pruebas se midieron **2,87 GiB de RAM libre y 425,76 GiB libres en D:**. No se listaron procesos Python o SUMO previos en esa comprobación.

Hay 104 archivos de pruebas unitarias, 17 de integración, 7 de seguridad y 7 de extremo a extremo, además de auxiliares y fixtures. El número de pruebas aprobadas refleja parametrizaciones y casos ejecutados; no equivale al número de requisitos científicamente validados.

Se revisaron los controles de XML con `defusedxml`, límites de lectura y descompresión, rutas relativas y enlaces, argumentos de procesos sin shell, timeout/cancelación, publicación con locks y escape de HTML. Las pruebas actuales no omiten los antiguos casos de enlaces simbólicos: la única omisión es la indicada en la tabla. No se detectó una carga ejecutable de modelos externos en el código revisado. DEV17 y DEV28 aún deben completar sus verificaciones previstas.

La consulta de vulnerabilidades es puntual y depende de la base disponible al ejecutarla. No sustituye la revisión del código local ni acredita ausencia de vulnerabilidades desconocidas.

## 5. Datos, procedencia e integridad

### 5.1 Insumos utilizados

El caso `caso-001` representa Frutales con Javier Prado y tiene origen `field`; su demanda de desarrollo `ESC-SINT-001` tiene origen **`synthetic`**, con fuente `SUPUESTO-PO-2026-10-31`. Se comprobó una demanda total de **5340 veh/h**. No hay aforos de campo que conviertan ese escenario en una observación real.

Se conservan originales de SUMO, versiones propuestas, red del caso, rutas y tipos vehiculares provisionales. Las restricciones actuales admiten ciclo de 120–240 s y cuatro duraciones variables: t1, t3, t5 y t7. El programa vigente utilizado tiene ciclo de 206 s. La aceptación de limitaciones de R1 no equivale a calibración del modelo de tráfico.

La demanda excluye buses en Frutales y deja los accesos menores M10, M18 y M19 en cero. Las clases y equivalencias de Webster son parámetros provisionales. La validación ejecutada del caso comprueba su estructura, reglas y compatibilidad con la red; no verifica la exactitud de las observaciones de campo.

### 5.2 Almacén publicado

| Familia | Carpetas examinadas |
|---|---:|
| Corridas | 133 |
| Entradas preparadas | 129 |
| Programas | 22 |
| Recepciones | 5 |
| Copias de originales | 3 |
| Etiquetas | 1 |
| **Total** | **293** |

De ellas, 290 son íntegras y 3 tienen formato antiguo no reconocido: `derivados/recepcion/f3-pruebas`, `derivados/recepcion/f4-pruebas` y `originales/sumo/R0-provisional`. No se encontraron carpetas alteradas, temporales ni incompletas en las familias examinadas.

Las 133 corridas tienen estado de proceso `succeeded`. Ese estado indica que el proceso y sus salidas cumplieron las comprobaciones de ejecución; **no significa que la corrida carezca de choques, teletransportes o viajes inconclusos**.

El inventario de `datos/ejecuciones` contiene 2370 archivos y 2 953 969 901 bytes. El inventario de metadatos también abarca casos, derivados, escenarios editables, originales, propuestas y revisiones. No encontró un conjunto publicado de escenarios y particiones persistente para entrenamiento; las actas de DEV11 y DEV12 describen demostraciones en espacios temporales. Esto permite probar el código, pero todavía no aporta un corpus entrenable del caso.

## 6. Simulaciones y resultados contrastados

### 6.1 Piloto DEV14

La etiqueta conservada es `label-dd4f47b69f2631e0`, en `datos/derivados/referencias/caso-001/20261103T163554Z_decb039e/`. Mantiene estado **`no_reference`**, motivo **`no_eligible_finalist`**, plan nulo y evidencia **`fixture_only`**.

La traza y los manifiestos confirman:

- 21 candidatos: 20 del presupuesto y el vigente auxiliar.
- 63 corridas de búsqueda y 39 de finalistas: **102 corridas únicas**.
- **50 limpias de 102**. Hay 36 con teletransportes, 32 con cohorte incompleta y 13 con choques. Las causas se solapan; no deben sumarse como si fueran corridas diferentes.
- Coincidencia entre los 102 resultados de la traza y sus corridas en semilla, teletransportes y choques: **ninguna discrepancia**.
- Un único hash de red, demanda y escenario para las 102 corridas; semilla de demanda 100, cohorte de 1338 vehículos y final común de 2100 s.
- Semillas de búsqueda 1001–1003 y de finalistas 2001–2013. Ninguna semilla final 3001–3013 aparece en ese piloto.

La demanda materializada compartida tiene SHA-256 `d375932a3940b39b58a7f83214f1da66e2ade38cce8a55777e3c915428fad78c`. Su igualdad, junto con los hashes de red y los horizontes, respalda la comparabilidad de los insumos utilizados.

El acta informa 445 s de ejecución y unos 2,54 GB para el piloto. Esas son mediciones históricas del piloto, no un benchmark repetido durante la auditoría. La proyección de 11 horas y 220 GB para DEV24 sigue siendo una estimación, sujeta a presupuesto, escenarios y recursos definitivos.

La sensibilidad de DEC06 sigue siendo decisiva: permitir una semilla problemática elegiría otro plan que permitir dos. Las medias calculadas solo con corridas limpias son exploratorias y condicionales a esa selección. No constituyen una comparación final del estimador ni justifican escoger el umbral para favorecer un ganador.

### 6.2 Recálculo de DEV19

Se recalcularon directamente desde `cohorte.csv`, `tripinfo.xml` y `fcd.xml` las 13 semillas 100–112 con la zona ampliada. Se usó una implementación separada de las fórmulas, sin llamar al módulo de evaluación para obtener esos resultados. Se conservaron N, tiempos y zona. El cálculo de cola incluye los ticks con cero vehículos; el de detenciones aplica la regla de primera aparición y continuidad temporal.

| Población | Corridas | Demora media (s/veh) | Cola media (veh) | Detenciones/veh |
|---|---:|---:|---:|---:|
| Las 13 semillas | 13 | 161,1334 | 121,3972 | 1,3964 |
| Sin teletransportes ni choques | 6 | 103,7709 | 89,1239 | 1,1836 |

Los valores coinciden con los redondeos publicados en el cierre de DEV19: 161,1 s, 121,4 vehículos y 1,40 detenciones; y 103,8 s, 89,1 y 1,18 para las limpias.

Además se compararon tres corridas del piloto contra `evaluate_run`: una limpia de búsqueda, una limpia de finalistas y una con teletransportes. Coinciden demora, cola media, cola máxima y detenciones. Por ejemplo, la corrida limpia `20261103T162829Z_simulation_eeffbe09` da 110,9045 s, 94,3133 vehículos y 1,1756 detenciones/veh, con 1338 viajes terminados y 900 ticks de cola. La corrida problemática conserva sus métricas en bruto, pero la selección la descarta según el protocolo.

Esta coincidencia comprueba la aplicación de las fórmulas sobre las salidas conservadas. No es una comprobación contra mediciones reales. La demora sigue siendo `timeLoss + departDelay` del recorrido modelado; no debe llamarse exclusivamente demora de control del cruce. Los teletransportes alteran esa interpretación física.

### 6.3 Webster

Se ejecutó el cálculo actual con las tres saturaciones configuradas. Los resultados coinciden con las actas:

| Saturación (veh/h/carril) | Y | L (s) | Cálculo C0 (s) | Resultado |
|---:|---:|---:|---:|---|
| 1500 | 0,822933 | 19 | 189,1943 | Aplicable; t1/t3/t5/t7 = 108/26/25/6, ciclo 189 s |
| 1800 | 0,685778 | 19 | 106,6124 | No aplicable: menor que 120 s |
| 1900 | 0,649684 | 19 | 95,6280 | No aplicable: menor que 120 s |

La adaptación se identifica como `webster-solapes-v1` y los parámetros siguen provisionales. La fuerte sensibilidad a la saturación y la traducción de verdes requieren DEC08. El plan de 1500 cumple las restricciones representadas; esta auditoría no lo declara mejor en SUMO ni aprobado por tránsito.

## 7. Hallazgos y acciones propuestas

Severidad **alta**: puede comprometer la identidad o validez del experimento. **Media**: falla funcional localizada o riesgo de interpretación, operación o reproducción. **Baja**: cierre documental pendiente. Las acciones son recomendaciones para fases que autorice el PO; no fueron implementadas en esta auditoría.

| ID | Severidad | Hallazgo | Evidencia principal |
|---|---|---|---|
| A01 | Alta | La identidad de reanudación no cubre el contenido de insumos y medición | `identidad.json`; `referencias/evaluation.py:145` |
| A02 | Media | Webster lanza `KeyError` con un acceso válido en cero | `diagnosticos.json`; `referencias/baselines.py:775` |
| A03 | Media | Procedencia ambigua de las métricas de demanda sintética | `recalculo.json`; `evaluacion/run_metrics.py:155` |
| A04 | Media | La regla de ignorados de la puerta contradice el material personal excluido | `puertas.json`; `scripts/check.ps1:25` |
| A05 | Media | Direcciones invertidas y dependencia del modelo contradictoria en actas | Actas DEV15 F0–F3 y cierre DEV14 |
| A06 | Media | Parte de la reproducción histórica depende de guiones temporales | Acta DEV14 F4 y evidencia archivada |
| A07 | Media | ADR usados por la implementación siguen como propuestas | `docs/adr/README.md` y DEC09 |
| A08 | Baja | DEV04 no tiene cierre formal separado | Acta de aforos y contexto |

### A01. Reanudar puede recuperar resultados de otra demanda

`search_identity` incluye los IDs y algunos parámetros, pero omite la huella completa del escenario, demanda, rutas, tipos vehiculares, caso/red y protocolo de medición. `_load` compara esa identidad y recupera los resultados anteriores; los trabajos ya anotados se omiten al continuar.

**Reproducción:** en un fixture de auditoría se cambió un flujo de 400 a 500 veh/h conservando el ID. La identidad resultó idéntica y `_load` aceptó un resultado guardado. Cambiar el umbral de cola de 0,1 a 0,2 m/s tampoco cambió la identidad. El fixture no usa las corridas reales del piloto.

**Consecuencia:** después de editar una demanda o definición de medición y reutilizar la bitácora, se pueden mezclar o publicar resultados antiguos bajo una configuración nueva. La identidad también interviene en los identificadores de búsqueda y etiqueta. No se encontró que esto haya contaminado el piloto auditado: sus 102 manifiestos tienen los mismos insumos.

**Acción:** incluir huellas canónicas de todos los insumos científicos y versiones efectivas; comprobar los vínculos al recuperar resultados. **Aceptación:** cambiar demanda, semilla de llegadas, horizontes, rutas, tipos, red o métricas impide reutilizar la bitácora; una reanudación intacta sigue siendo equivalente. Añadir pruebas para cada cambio, además de las actuales de candidatos y epsilon.

### A02. Flujo cero produce una excepción sin estado de dominio

Con el fixture válido de dos movimientos y demanda `N_S=1200`, `E_W=0`, `webster_plan` termina con `KeyError: 'demo_E_0'`. El dominio admite cero. El cálculo omite los carriles de razón cero al crear `greens`, pero el recorrido puede conservar uno de ellos; `_split` lo busca directamente en ese diccionario.

**Acción:** definir explícitamente cómo se trata ese carril y sus mínimos. Si Webster no puede producir un plan, devolver `not_applicable` con motivo. **Aceptación:** casos con un acceso en cero, todos en cero y varios carriles compartidos producen un resultado tipado y nunca una excepción de diccionario. La prueba actual de carril sin flujo no cubre esta ruta completa de planificación.

### A03. `origin` puede interpretarse como procedencia científica incorrecta

En las tres corridas recalculadas, el escenario es sintético, pero `RunMetrics.origin` devuelve `field` porque copia el origen del caso. El docstring explica ese significado, aunque el campo aislado no distingue caso y demanda.

**Consecuencia:** un consumidor de DEV20 podría rotular como de campo una evaluación de demanda supuesta. No se encontró una etiqueta principal falsamente aprobada: el piloto conserva `fixture_only`. Los valores numéricos coinciden con el recálculo.

**Acción:** acordar campos explícitos para origen del caso, origen de la demanda y estado de evidencia; versionar el resultado cuando corresponda. **Aceptación:** caso de campo + escenario sintético permanece inequívocamente sintético en métricas, exportaciones y vistas.

### A04. El árbol actual no satisface la comprobación de archivos ocultos

La modificación previa de `.gitignore` excluye `docs/presentaciones/`. Hay dos HTML personales en esa carpeta. La regla de `check.ps1` considera cualquier archivo ignorado bajo `docs` como código oculto y los rechazaría.

Las puertas de código ejecutadas pasan. No se ejecutó de nuevo el script completo para repetir esos mismos pasos: se reprodujo su regla de ignorados y detectó los dos archivos. Por ello no corresponde afirmar que toda la puerta integrada pasa en este árbol.

**Acción:** acordar una excepción limitada para la categoría de material personal, manteniendo la comprobación de fuentes. **Aceptación:** el material personal sigue excluido de publicación y un archivo de código realmente oculto continúa haciendo fallar la puerta.

### A05. Coherencia documental de direcciones y orden de tareas

El caso asigna t5 a Frutales sur→norte y t5+t6+t7 a norte→sur. El plan DEV15 y sus actas F0, F1, F2 y F3 contienen referencias invertidas; por ejemplo, F2 líneas 33 y 60 y F3 líneas 20–21 y 52. La corrección del contexto no corrigió todos esos archivos. El cálculo usa IDs de carril y reproduce las cifras publicadas; no se demostró un intercambio numérico de los planes.

El cierre de DEV14, línea 54, pide DEV24 «antes que cualquier modelo». El documento técnico 02 sitúa DEV16 en el recorrido sintético y DEV24 después de la validación del caso. **Manda el documento técnico.**

**Acción y aceptación:** corregir las referencias conservando una nota de enmienda; comprobar todas las menciones contra el mapa de movimientos y dejar inequívoca la separación entre modelo sintético y corpus principal.

### A06. Reproducción histórica incompleta como procedimiento portable

El acta de DEV14 F4 indica que el guion del piloto y el de sus mutaciones quedaron en una carpeta temporal de sesión. En el repositorio existe el ensayo de sensibilidad anterior, pero no un controlador versionado del piloto exacto ni todos los guiones de mutaciones declarados en actas posteriores. La evidencia de pruebas estructurada archivada en `docs/evidencia` corresponde a una versión anterior de 1920 pruebas.

Los manifiestos y resultados actuales permiten comprobar integridad y recalcular métricas, como se hizo aquí. Repetir todo el procedimiento histórico todavía exige reconstruir llamadas y configuración desde las actas. No se atribuye a esta observación pérdida de las 102 corridas conservadas.

**Acción:** archivar un procedimiento ejecutable del piloto, configuración, comando, versión y registro de pruebas por hito. **Aceptación:** un analista puede reproducir un piloto pequeño en una carpeta nueva usando un comando documentado, y distinguir el ensayo original de su réplica.

### A07–A08. Cierre de decisiones y DEV04

ADR01–ADR08 siguen como propuestas en el índice, aunque la implementación ya depende de varias. El documento 02 pide registrar la adopción antes de depender de ellas. Corresponde a DEC09 resolver ese estado sin presentar como aprobada una decisión pendiente del PO.

DEV04 tiene implementación y evidencia sintética, pero no se encontró cierre formal separado. Registrar su cierre técnico y sus pendientes de campo evitaría confundir funcionalidad implementada con validación de aforos reales.

## 8. Condiciones científicas pendientes

Estas condiciones ya forman parte del plan; no se presentan como defectos nuevos del software:

- **DEC04:** zona y fronteras. Javier Prado tiene una diferencia documentada entre la longitud modelada de 471 m y la medida de 800 m. La auditoría no volvió a medirla ni confirmó que explique los atascos.
- **DEC06:** tratamiento de teletransportes, choques y censura. Sigue la regla estricta del piloto. Revisar drenaje o geometría requiere nuevos experimentos autorizados. Un umbral elegido después de observar qué plan gana debe declararse exploratorio y comprobarse en datos independientes.
- **DEC05 y DEV22–DEV23:** aforos y observaciones independientes, calidad, calibración y validación de SUMO. Sin ellas no se acredita OE2 ni ENT2.
- **DEC07:** dominio, grupos, presupuesto, repeticiones, margen y análisis de incertidumbre antes de la prueba final.
- **DEC08:** especialista, saturación, pérdidas y adaptación de Webster. Cumplir restricciones del archivo no equivale a aprobación de tránsito.
- **Peatones, velocidades y tipos:** las limitaciones y parámetros provisionales del caso deben acompañar los resultados hasta su comprobación.

La etiqueta local actual es `no_reference`: no suministra una salida objetivo entrenable para ese escenario. DEV16 puede desarrollar su código con fixtures sintéticos adecuados; el corpus del caso necesita referencias válidas y cobertura documentada. No debe sustituirse el plan nulo por un ganador elegido informalmente.

## 9. Orden recomendado de atención

1. Corregir A01 y añadir regresiones de identidad y reanudación antes de ampliar búsquedas.
2. Corregir A02 y resolver la procedencia de A03 antes de integrar los comparadores y los reportes.
3. Corregir las actas de A05 y el conflicto de la puerta A04; registrar el procedimiento reproducible de A06.
4. Resolver DEC09 y formalizar el estado técnico de DEV04.
5. Continuar las fases aprobadas de DEV15 y el recorrido sintético, manteniendo separadas las decisiones de campo y del experimento principal.

Complejidad global de la auditoría: alta; esfuerzo grande; riesgo de la revisión: medio por el volumen y la interpretación de evidencia. Las correcciones A01 y A03 requieren especial cuidado de contratos y trazabilidad. Cada implementación debe tener su fase autorizada.

## 10. Índice de evidencia nueva

Las siguientes rutas son relativas a `datos/reportes/auditoria/2026-11-03/`:

| Archivo | Qué permite comprobar |
|---|---|
| `fuentes.json` | Inventario y SHA-256 de fuentes, pruebas, contratos y actas incluidas |
| `entorno.json` | Versiones del entorno y timestamp registrado con offset |
| `pytest.log` | Comando y resumen final de la suite capturado por la herramienta; omite el progreso de puntos |
| `puertas.json`, `ruff-*.log`, `pyright.log`, `contratos.log` | Resultados de calidad ejecutados |
| `dependencias.json` | Respuesta de la consulta de vulnerabilidades |
| `inventario-datos.json`, `corridas.json` | Inventario de archivos y de las 133 corridas |
| `integridad.json` | Estado individual de las 293 carpetas publicadas |
| `piloto.json`, `comparabilidad.json` | Resultado, causas, semillas y coincidencia de insumos del piloto |
| `diagnosticos.json` | Validación del caso, fallo de flujo cero y sensibilidad de Webster |
| `identidad.json` | Reproducción de A01 sobre un fixture separado |
| `recalculo.json`, `dev19-recalculado.json` | Comparaciones numéricas y recálculo de las 13 semillas |
| `auditar.py`, `reproducir.py`, `README.md` | Procedimientos y límites para repetir las comprobaciones |

El primer guion se interrumpió inicialmente al importar un auxiliar desde una ruta incompleta. Se corrigió la ruta; el segundo guion completó los diagnósticos sin repetir las puertas ya terminadas. Fue un error del procedimiento de auditoría, no un fallo del producto, y queda registrado para reproducir lo realmente ejecutado.

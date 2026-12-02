# Auditoría integral del desarrollo, las simulaciones y la tesis

**Corte:** 8 de noviembre de 2026, hora de Lima. **Git:** `e0976dc9dbf7f8a28691f4cb1966020f314106ca` en `main`, igual a la referencia local `origin/main`.  
**Escrito para:** el Product Owner, el equipo técnico y el asesor de la tesis.  
**Alcance:** código y arquitectura, QA, seguridad y operación, datos y reproducibilidad, metodología y consistencia de la tesis v2.6.

## 1. Dictamen

**Los resultados publicados del prototipo cuadran con sus fuentes.** Las 143 corridas cargadas tienen métricas enlazadas por huella. Volví a calcular la demora o su cota inferior desde las salidas de SUMO en las 143 y obtuve las mismas cifras. Los resultados consultados de PostgreSQL y del panel coinciden. Las 156 unidades de conciliación tienen una explicación completa en el catálogo.

**El proyecto acredita el funcionamiento técnico con demanda sintética.** La geometría corresponde a Javier Prado–Los Frutales y la representación figura como `unverified`. La base vigente registra cero aforos, contrastes de calibración, particiones, modelos y experimentos finales. El piloto dio `no_reference`. La tesis todavía requiere evidencia de campo, un corpus utilizable, entrenamiento y una evaluación final independiente para responder a la pregunta de investigación.

**DEV31 está cerrada por el PO con reservas documentadas.** El panel tiene permisos acordes con su propósito. La escucha de PostgreSQL en todas las interfaces y la prueba intermitente de reconstrucción conservan el tratamiento aprobado por el PO. El respaldo probado corresponde al mismo esquema y a un corte anterior de datos.

## 2. Estado del desarrollo por tramo

| Tareas | Evidencia y alcance | Pendiente relevante |
|---|---|---|
| DEV00–DEV03 | Recepción R0/R1, configuración del proyecto, contrato del caso, red y programa de tiempos fijo. En la recepción R1, el acta registra réplica de 2 523 viajes y QA23/QA24 revisados por el PO. | R1 tiene limitaciones aceptadas para desarrollo, incluida la falta de pasos peatonales modelados. El caso conserva `representation_status: unverified`. |
| DEV04–DEV05 | Importación, normalización y calidad de aforos probadas con datos sintéticos. Se distinguen cero observado y faltante. | DEV04 figura «hecho» en el panel y tiene acta de implementación, con cierre separado pendiente. Los aforos de Frutales y su control manual corresponden al trabajo de campo. |
| DEV06–DEV10 | Preparación y ejecución de SUMO, conciliación de cohortes, publicación y réplica, informes del caso/datos y protocolo. | La ejecución técnica y los informes de desarrollo tienen alcance distinto de las pruebas integrales del estimador y de la calibración. |
| DEV11–DEV13 | Generación reproducible, partición por familias y factibilidad/corrección determinista. DEV12 documenta 36 escenarios en un espacio de ensayo, repartidos 24/6/6, con proporciones provisionales. | Falta el conjunto que se usará para DEV16 y la parte de QA15 que comprueba que entrenar y seleccionar siguen siendo independientes de la prueba. |
| DEV14–DEV15 y DEV19 | Búsqueda piloto, comparadores y medición por cohorte, con demora, cola y detenciones. Las actas conservan los resultados fallidos y las razones de exclusión. | El piloto histórico quedó sin etiqueta entrenable. Webster y la zona de medición conservan supuestos provisionales. |
| DEV31, incluidas C0–C3 y F5–F8 | PostgreSQL reconstruible desde artefactos, conciliación, cegado, respaldos, panel HTML de diez páginas, ADR12 y documentación v1.1. Cierre formal aprobado. | QA34 parcial, QA35 y QA36 con reserva. Falta el ensayo a escala de DEV16. |
| DEV16–DEV18 y DEV20–DEV30 | Tareas pendientes según matriz y panel. El contrato de modelo y las tablas vacías anticipan las siguientes fases. | Generación de etiquetas, entrenamiento, selección, consulta, comparación y evaluación del caso validado. |

El código está organizado como aplicación local modular. SUMO se ejecuta en su módulo de simulación y los cálculos experimentales operan sobre archivos publicados. PostgreSQL es la copia de consulta descrita en ADR12. Revisé estas fronteras en el código, en las pruebas de arquitectura y en las fuentes de los gráficos. La revisión de código fue por recorridos críticos y hallazgos previos.

## 3. Procedencia y conservación de datos

| Elemento | Resultado |
|---|---|
| Caso `caso-001` | Red R1, 23 movimientos, 4 clases vehiculares, 9 tramos, ciclo de referencia de 206 s. El origen del caso es `field` y su validación de campo está pendiente. |
| Demanda usada para las métricas | `ESC-SINT-001`, 5 340 veh/h según el acta del piloto. **143/143** con `case_origin=field`, `demand_origin=synthetic`, `evidence_origin=synthetic`. |
| Inventario oficial de carpetas | `runs verify --workspace datos`: código 0, **460 íntegras, 0 alteradas, 0 incompletas, 0 temporales y 3 desconocidas**. El inventario incluye familias de artefactos, por lo que 460 es un conteo de carpetas reconocidas. |
| Manifiestos de ejecución | **146** manifiestos. Coincidieron **1 010** huellas de entradas y **1 448** de salidas declaradas. Las tres exclusiones DEV00 se conservan como evidencia histórica. |
| Métricas, raíces y reportes | **143** archivos de métricas coinciden con su manifiesto y la huella del manifiesto de la corrida. **298** raíces de la referencia Git y **9** miembros de los manifiestos del panel y la evidencia F7 coinciden. |
| Conciliación de catálogo | **156 = 146 corridas + 10 unidades adicionales**: 1 caso, 3 protocolos, 1 escenario, 1 búsqueda, 1 comparador y 3 decisiones. **153 cargadas = 143 corridas + 10 unidades** y **3 corridas excluidas con decisión**. |

Los **130 manifiestos de métricas 1.0.0** quedan como legado aceptado. Los **13 de versión 1.1.0** corresponden a la publicación posterior del plan vigente y contienen la huella del protocolo. Los manifiestos de métricas describen la publicación; el contenido de métricas tiene su propia versión.

## 4. Simulaciones y resultados contrastados

| Serie | Corridas cargadas | Lectura del resultado |
|---|---:|---|
| DEV14, búsqueda y finalistas | **102** | 21 candidatos × 3 semillas de búsqueda = 63; 3 finalistas × 13 semillas = 39. El piloto duró 445 s según su acta. La traza registra 50 limpias, 36 con teletransportes y 32 con cohorte incompleta; las categorías de problemas se solapan. Los 102 IDs están en el panel. |
| DEV19, diagnóstico | **28** | Dos series de 14, con definiciones de zona distintas. La serie de aproximación contiene las 13 semillas 100–112 y una réplica de la 100, cada una con 1 338 vehículos solicitados. Se mantienen separadas para comparar cola y detenciones. |
| Plan vigente con semillas de finalistas | **13** | Semillas 2001–2013, protocolo del piloto. 4 corridas limpias y 9 con teletransportes. Media de las 4 limpias: **101,59 s/veh**. |
| **Total** | **143** | Las 39 corridas de finalistas ya forman parte de las 102. Las 3 corridas históricas excluidas elevan a 146 el número de carpetas de ejecución. |

### Comparación pareada de desarrollo

Comparé demoras de los dos planes cuando coincidía la semilla, ambas corridas tenían demora completa y ambas carecían de teletransportes y choques. Las diferencias son candidato menos plan vigente.

| Finalista | Semillas válidas en ambos planes | Diferencia media |
|---|---|---:|
| 176 s, `eef59d99` | 2008 y 2012 | **−23,83 s/veh** |
| 221 s, `965408b3` | 2001, 2008, 2009 y 2012 | **+27,18 s/veh** |
| 143 s, `ced3ae82` | 2001 | **−6,49 s/veh** |

El finalista de 176 s quedó limpio en **11/13**. El de 221 s no tuvo choques ni teletransportes, pero la semilla **2007** dejó una cohorte incompleta, por lo que solo **12/13** fueron válidas. Las comparaciones coinciden con el acta al redondear y describen una demanda sintética. La semilla es la unidad de emparejamiento y los 1–4 pares válidos limitan la interpretación.

### Webster y reglas de factibilidad

- Webster se evaluó en **10 escenarios × 3 supuestos de saturación = 30 cálculos**. Aplicó en **1/30**, con **1 500 veh/h por carril**. Con el supuesto base de **1 800** no aplicó. El plan aplicable de 189 s tuvo **3 corridas de control fuera del lote de 143**, con **1 limpia**. El parámetro sigue provisional hasta DEC08.
- DEV13 registra **20 000 propuestas** con **29,65 %** de factibilidad antes y **100 %** después entre las evaluadas, y **76,22 %** de cobertura sobre todas las recibidas. Las tres cifras usan denominadores distintos. El acta reporta además **3 000/3 000** planes corregidos compilables en la red. Es un ensayo del corrector con propuestas controladas.
- El acta de réplica de DEV14 registra **102/102** resultados iguales al piloto original. En esta auditoría revisé sus artefactos y recalculé sus métricas desde las salidas guardadas. La réplica completa de SUMO se cita como evidencia histórica.

### Recálculo de esta auditoría

1. Leí `tripinfo.xml` y `cohorte_conciliada.csv`. Sumé `timeLoss + departDelay` sobre la cohorte, conservando la espera hasta el fin para los no insertados según el protocolo. Dividí por solicitados y cotejé las medias completas o las cotas inferiores según el estado.
2. Coincidieron **111 medias completas y 32 cotas inferiores**, con diferencia máxima **0 s/veh** en la comparación numérica. Una media completa indica que terminó la cohorte; la elegibilidad añade el control de incidentes y demás reglas del protocolo.
3. En **143/143** corridas, los teletransportes y choques de `statistics.xml` coincidieron con las métricas. Comparé la secuencia de cola publicada con la base, paso, acceso y ventana. Coincidieron **1 001 arreglos**, **2 102 100 valores**, en **143/143** corridas.
4. Las **143 filas** de resultados consultadas en la base coincidieron con el panel en los diez campos comprobados, incluido el ID, estado de demora, demora/cota, incidentes, cola y detenciones. Los protocolos de corrida y métricas de búsqueda/finalistas tienen **0 discrepancias**.

El cálculo independiente cubrió demora, cohorte e incidentes. La comprobación de cola verificó su copia por paso en PostgreSQL frente al JSON publicado. Las trayectorias FCD se verificaron por huella; su cálculo de cola desde las trayectorias corresponde al recálculo oficial registrado en F7 y a sus pruebas.

## 5. Pruebas, seguridad y operación

**Puerta de este corte aprobada.** `scripts/check.ps1` salió con código **0**. Ruff y formato pasaron (531 archivos), Pyright dio 0 errores, el esquema generado coincidió y pytest terminó con **5 520 pasadas y 1 omitida** en **16 min 11 s**. La omitida corresponde a `tests/unit/test_job.py:24` por Windows. Pasaron los **43/43 contratos**, la comprobación de archivos de código ignorados y la coherencia de Ruff 0.17.1. Antes de iniciar había **2,86 GiB libres**, PostgreSQL estaba en ejecución y la revisión de procesos SUMO/Python/pytest no encontró ninguno activo.

En el acta F6 constan **5 509 pasadas, 1 omitida, 43/43 contratos** y **145/145 ensayos de daño** sobre la batería de DEV31. En F7 constan **5 519 pasadas, 1 omitida y 1 fallo** en la segunda corrida de la puerta. El fallo ocurrió en la prueba de reversión P9 que se detuvo antes, en P8. El primer intento de F7 registró 81 fallos por memoria baja; sus repeticiones aisladas pasaron. Los **145/145** corresponden a la batería de mutaciones seleccionadas, y se citan como evidencia histórica.

| Control | Resultado de la revisión |
|---|---|
| QA32, carga verificada | Regresiones de rechazo por huella alterada y carga sin duplicación documentadas en C3 y en las pruebas de integración. |
| QA33, conciliación | Coincidencia en las comprobaciones nuevas de archivos, SQL y panel. F7 registró 143 corridas recalculadas, 2 882 archivos comprobados y 0 diferencias. |
| QA34, permisos y red | PostgreSQL **17.9** confirmó `listen_addresses='*'`. La evidencia F7 registró reglas de autenticación aisladas. El rol del panel tiene SELECT sobre **25/26 vistas**, **0** tablas de lectura y **0** de escritura en los seis esquemas de tablas revisados. D4 sigue pendiente. |
| QA35, cegado | Las pruebas en bases desechables cubren datos exclusivos, vínculos, planes, réplicas, diferencias y orden de hitos. En la base vigente hay **0 hitos, 0 particiones y 0 experimentos finales**. La evidencia de F7 verifica permisos en esa base y declara que no había escenarios cegados para buscar marcas. |
| QA36, recuperación | F7 documenta restauración exitosa del respaldo `20261108T183350Z.dump`, del esquema vigente, contra la huella de su propia ficha `9980fa13…`. La huella del corte con 143 corridas es `720c5dd1…`. El inventario local sigue mostrando ese respaldo como el más reciente y su SHA-256 coincide con el archivo de referencia. |
| QA37, comprensión del panel | Revisión del PO registrada. El cierre documenta revisión visual en Edge. La validación de otros navegadores, teclado y celular real sigue fuera de la evidencia actual. |

Las consultas nuevas a la base vigente usaron `semaforo_lectura` y `transaction_read_only=on`. `bd verificar` y `bd conciliar` están implementados con el rol de carga para leer el catálogo completo. Para esta auditoría se contrastaron sus informes guardados de F7 con huellas y consultas propias de solo lectura. El histórico de pruebas y ensayos está separado de los resultados ejecutados hoy.

## 6. Seguimiento de las auditorías anteriores

| Hallazgos anteriores | Estado en este corte |
|---|---|
| A01–A05, identidad, flujo cero, procedencia, archivos ignorados y direcciones | Correcciones registradas y presentes en el historial. El piloto conserva sus vínculos y las 143 métricas distinguen caso, demanda y evidencia. |
| A06, reproducción histórica | Avance acreditado con el guion versionado y la réplica de DEV14. Parte de los ensayos tempranos se reconstruye desde actas y artefactos; reproducir todos en otra laptop permanece pendiente. |
| A07, DEC09 | Cerrado. ADR01–ADR08 aceptadas con precisiones. ADR05/ADR08 tienen implementación futura. |
| A08, DEV04 | Acta de implementación sintética disponible; falta un cierre formal separado y queda por validar aforos de campo. |
| B01–B06 y B08–B09 | C0–C3 cubren catálogo bidireccional, cegado, hitos coherentes, protocolos, escenarios generados, huellas, acceso sin cohorte y cola por paso. El acta C3 mapea cada punto a sus pruebas. Los recálculos nuevos corroboran el lote activo. |
| B07, red | D4 pendiente bajo la decisión D15 del PO. La escucha en todas las interfaces fue comprobada de nuevo. |
| B10, respaldos | El control de versión y la restauración están acreditados. Queda el desfase entre el último respaldo y las 13 corridas posteriores. |
| N1–N6 y ACU-17 | Regresiones de réplicas, relaciones, reglas, reversión, exclusiones y concurrencia registradas en C3. Se mantiene la reserva de la prueba intermitente de P9. |

## 7. Hallazgos vigentes y criterios de cierre

La criticidad refleja el impacto en el objetivo científico, la interpretación del resultado o la operación. La dificultad es una estimación de implementación y verificación.

| ID | Criticidad / dificultad | Evidencia e impacto | Criterio para cerrar |
|---|---|---|---|
| I01. Evidencia de campo y validez del caso | **Alta / Alta** | La base tiene 0 aforos y 0 contrastes de calibración. El caso se identifica como de origen de campo y representación sin validar. Quedan la diferencia 471 m frente a 800 m en Javier Prado, la modelación peatonal y el contraste del plan de 206 s. | DEV22–DEV23 deben producir observaciones y controles manuales, calibración y validación independientes, y una versión de red y plan documentada. Dejar explícito el ámbito de demora, cola y detenciones. |
| I02. Regla C y corpus de entrenamiento | **Alta / Media-alta** | DEC06 y el lote 6→40 constan como decisión del PO. El código de selección mantiene `selection-1.0.0` con elegibilidad estricta y el plan DEV16 aún enumera DEC06/DEC09 como decisiones por tomar. El piloto tiene plan nulo. | Consolidar la decisión vigente en el plan, versionar y comprobar la regla para el lote de desarrollo, guardar motivos y cobertura, medir los seis casos iniciales y validar la partición por familias antes de escalar. |
| I03. Uso de resultados en la tesis | **Alta / Media** | El §4.2.2.3 dice 143 corridas sin desglose, la Figura 13 enseña semillas de búsqueda y la comparación posterior tiene 1–4 pares válidos. Webster usa denominadores distintos. | Añadir 102 + 28 + 13 y citar actas por serie. Si se añaden diferencias de demora, incluir número de pares y procedencia sintética. Precisar 1/30 cálculos y 1/3 controles limpios de Webster. |
| I04. Completitud de tesis y denominadores de QA | **Alta para entrega / Media** | V2.6 renderizada en 156 páginas, con resumen y abstract de plantilla, capítulo 5 pendiente y 95 apariciones de `[COMPLETAR…]`. El 27/30 de Tabla 56 cubre 7 de 8 historias; HU14 queda fuera. La Tabla 60 resume HU15 como 5/5 mientras QA34 es parcial y QA35–QA36 tienen reserva. | Completar con evidencia o declarar ausencia de registro, delimitar denominadores y separar conformidad del PO del cumplimiento de cada QA. Incluir HU15 en el roadmap. El Anexo J ya referencia 17 actas existentes. |
| I05. Alcance del cegado y acceso | **Media / Media** | La frase «ninguna consulta» del §3.1.6 exagera la garantía. El rol de carga conserva lectura completa y el panel solo tiene vistas autorizadas. La base activa carece de una prueba cerrada real. | Explicar qué roles quedan cegados y repetir el barrido con evidencia representativa antes de publicar la evaluación final. Mantener el control de archivos reservados, además de la base. |
| I06. Escucha de PostgreSQL | **Media / Baja técnica** | Servicio en todas las interfaces. El archivo de reglas registrado en F7 restringe autenticación, y el PO aceptó D15 para las condiciones de esta laptop. | Aplicar D4 en el momento acordado, con reinicio autorizado y comprobación de la escucha y de las reglas efectivas. |
| I07. Reversión intermitente | **Media / Media** | El cierre registra 3/20 fallos en P8 y un diagnóstico de 25 repeticiones sin reproducción. La prueba pasó en la puerta nueva. La causa de los tres fallos sigue sin comprobar. | Registrar conexiones y tiempos de la candidata en bases desechables, reproducir el corte P8/P9 y comprobar la corrección. El PO dejó la investigación para el final. |
| I08. Respaldo anterior al último lote | **Media / Baja-media** | El respaldo más reciente restaura la huella de 130 corridas. Las 13 nuevas están respaldadas como archivos con huella y forman parte de la base actual. | En el próximo hito acordado, respaldar el estado completo y cotejar la huella restaurada con la referencia de ese corte. Conservar las bases anteriores según D12. |
| I09. Diagramas de arquitectura | **Media / Baja-media** | AT3 coloca el rótulo de P6 después de D11. El plan exige pruebas P6 previas y el comando de cambio valida su declaración. AT4 promete rastro automático en Git; AS2 afirma carga de todo lo publicado; AS4 une datos locales con GitHub público en una misma flecha. | Corregir el orden de las pruebas y distinguir la declaración posterior. Mostrar detección al verificar huellas, la ruta de exclusión y el flujo de publicación de código separado de los datos. |
| I10. Trazabilidad documental y operación | **Baja-media / Baja-media** | El acta final conserva la diferencia 143/156 como pendiente, y el nombre anterior del Word. DEV04 aparece hecho con evidencia sintética y sin cierre separado. El ensayo a escala y la instalación en otra laptop siguen pendientes. | Enlazar el desglose comprobado en la próxima actualización documental; referir la ruta actual del Word y cerrar formalmente DEV04 según su alcance. Medir almacenamiento, carga y conciliación al comenzar DEV16. |

## 8. Fuentes y registro de verificación

- Diseño vigente: `documentacion/documentos/01_Diseno_tecnico.md`, `02_Requisitos_y_plan.md`, `03_Pruebas_y_operacion.md`, matrices 1.1 y ADR01–ADR12.
- Desarrollo: inventario de 134 archivos de actas versionados, revisión de actas de cierre y de evidencia de DEV00–DEV15, DEV19, DEV31 F4c C3, F6–F8 y DEV31, plan DEV16 y decisiones en `documentacion/CONTEXTO.md`.
- Datos: `datos/casos/caso-001/`, `datos/escenarios/caso-001/ESC-SINT-001.json`, `datos/ejecuciones/`, `datos/derivados/metricas/`, `datos/derivados/referencias/`, `datos/reportes/bd/20261108T233437Z/`, `datos/reportes/panel/20261108T233440Z/` y `docs/bd/huellas.json`.
- Resultados: actas DEV14 F4 y su réplica, DEV15 F5, DEV19 y plan vigente con semillas de finalistas. Tesis `documentacion/documentos/261-2097-11-RV-PI1-TPq v.2.6.docx`, SHA-256 `6190de10509fb7e581e201f0166bd10706e63a7a9a14b513e97c5dd8eba46a5e`, revisada en la inspección anterior y cotejada aquí con el lote y sus actas.
- Ejecuciones nuevas: `scripts/check.ps1`, `python -m semaforo runs verify --workspace datos` (código 0), `python tools/contracts/validar_paquete.py` (43/43, código 0), `scripts/verificar_busqueda.py` (102 corridas y 102 carpetas de entradas, código 0), recálculo independiente y consultas PostgreSQL de solo lectura. En el primer intento del recálculo se corrigió el filtro de cohorte para leer el valor real «sí» del CSV. El cotejo de colas se ejecutó con `defusedxml` del proyecto.
- El informe y la bitácora local registran este corte. Las comprobaciones con SUMO de la puerta usan datos de prueba. Los resultados del caso se cotejaron desde las corridas publicadas. El trabajo de campo, la validación científica final y los pendientes aceptados quedan bajo sus fases y decisiones respectivas.

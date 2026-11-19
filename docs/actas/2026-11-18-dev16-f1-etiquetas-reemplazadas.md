Escrito para: el Product Owner (la decisión) y el equipo técnico (cómo se aplicó).

# DEV16 F1: las 6 etiquetas del lote de prueba quedan reemplazadas

- **Fecha:** 2026-11-18
- **Decisión del PO:** opción 1, con la forma de aplicarla aprobada el mismo día: mover las etiquetas viejas fuera de donde las busca la carga (sin borrarlas) y reconstruir la base desde los archivos con el procedimiento de DEV31.
- **Respaldo previo:** `datos/reportes/bd/punto_de_retorno/sql-afadf606c1a2065b/20261118T121515Z.dump` (sha256 `6ebe09c61cef6105f8b4a248f852a21db99a04c49e9acf6da2a9ecb6ab9fb699`), hecho antes de cualquier cambio.

## Qué pasó

El lote de prueba de F1 etiquetó 6 escenarios con la regla C (`selection-1.1.0`, protocolo `CASO001_DEV16_DESARROLLO`) y dio 3 de 6 con referencia. El PO aprobó la regla `selection-1.2.0` (hasta 3 colapsos de 13 en los finalistas, solo desarrollo) y esos 6 escenarios se volvieron a etiquetar con ella (protocolo `CASO001_DEV16_DESARROLLO_V2`) **sin volver a simular**: las búsquedas nuevas usan las mismas 972 corridas (6 × 162).

Al cargar la base (`bd cargar`, carga `20261118T071002Z_ee7eb01d`), cada corrida queda con la primera búsqueda que la reclama. Las 6 búsquedas viejas reclamaron primero las 972 corridas; las 6 nuevas se saltaron («ya la usa otra búsqueda»). Las corridas no se cargaron porque sus métricas son del protocolo nuevo (`el protocolo de las métricas no es el de la corrida y su búsqueda`), y las 6 búsquedas viejas quedaron pendientes. Resultado: 34 etiquetas cargadas en vez de 40.

## Decisión

Las 6 etiquetas viejas quedan **reemplazadas** por las nuevas. Son el registro del lote de prueba con la regla anterior (D21: se guarda todo intento), no parte del conjunto de desarrollo.

| Escenario | Etiqueta reemplazada (regla C) | Búsqueda | Etiqueta vigente (regla 1.2.0) | Búsqueda |
|---|---|---|---|---|
| P2-N060-V01-S01 | `20261117T164206Z_3d93dc07` | `search-b356d8d8f2f73769` | `20261117T205623Z_2000779a` | `search-5983189b205e0120` |
| P2-N080-V01-S01 | `20261117T165319Z_bc3b1445` | `search-ebc5d8065263b4c8` | `20261117T205907Z_8aad3e25` | `search-faa55858cf1c3045` |
| P2-N100-V01-S01 | `20261117T171038Z_7c5cb115` | `search-ef065b109124ea24` | `20261117T210316Z_9c7d23f4` | `search-2300018409092032` |
| P4-N055-V01-S01 | `20261117T172053Z_dd3c21bd` | `search-c1b1f46eb49e3672` | `20261117T210903Z_160cbfd9` | `search-7c6c35c834d0e43c` |
| P4-N080-V01-S01 | `20261117T173129Z_4785d436` | `search-0a9bbe90452ab34d` | `20261117T211103Z_ba6e86bd` | `search-8837f4f2d1ab9db5` |
| P4-N095-V01-S01 | `20261117T174605Z_015668ee` | `search-ce356753607f4382` | `20261117T211446Z_c89130d2` | `search-2bfaafd85d7f53de` |

## Cómo se aplica

1. Las 6 carpetas de la columna «reemplazada» se mueven de `datos/derivados/referencias/caso-001/` a `datos/evidencia/dev16-desarrollo/etiquetas-reemplazadas/`, con el mismo nombre y sin cambiar su contenido. La carga solo busca etiquetas en `datos/derivados/referencias/`. Las bitácoras y los resúmenes del lote viejo quedan donde estaban (`datos/evidencia/dev16-desarrollo/<escenario>/`); su campo `label_folder` apunta a la ubicación anterior.
2. La base no se arregla a mano: sus tablas de control solo aceptan agregar, y la base debe poder reconstruirse desde los archivos (QA36). La base vigente recuerda las 972 corridas como «no cargables», así que una carga normal no basta.
3. Se reconstruye desde los archivos con el procedimiento de DEV31: `bd reconstruir preparar` (P0 a P5 y P7, en una candidata aparte), pruebas en base desechable (P6), aprobación del PO de las tres huellas (D11) y recién entonces `bd reconstruir cambiar` (P8 y P9). La base vigente se conserva como anterior (D12).
4. Se concilia (`bd conciliar`).

## Qué no es esta decisión

- No es un registro de decisión dentro de la base (`bd decidir`): esa herramienta solo cubre archivos que la carga ya registró como conflicto, y las búsquedas viejas no lo estaban. La decisión queda en esta acta y en la carpeta de etiquetas reemplazadas.
- No borra nada ni cambia el programa de carga.

## Resultado

**Aplicada el 2026-11-18.** La base vigente tiene las 40 etiquetas del conjunto de desarrollo y las 972 corridas que faltaban.

### Primer intento: detenido por memoria

La primera `bd reconstruir preparar` (08:03, candidata `semaforo_candidata_20261118130330`) llegó a 7,4 GB y siguió subiendo unos 2 MB/s, con 1,2 GB libres en el equipo. Se detuvo a las 11:00 para no comprometer la base vigente, que se verificó después en solo lectura: sus 11 379 archivos raíz no habían cambiado. Su registro está en `datos/reportes/bd/dev16-f1-20261118/preparar-detenida-memoria.log`.

**Causa:** la conciliación (`bd/conciliacion.py`) recalculaba las métricas de todas las corridas y las guardaba juntas hasta compararlas. Con 6 636 corridas no cabe en memoria. Se midió antes en base desechable que la carga de corridas no acumula memoria (1 500 corridas, unos 70 MB estables).

**Corrección** (commit `3239e01`): cada corrida se recalcula justo antes de compararla y se suelta. Las comparaciones no cambian. Las 33 pruebas de conciliación, cobertura y controles pasan.

### Segundo intento

| Paso | Resultado |
|---|---|
| P0 la base vigente coincide con su referencia | ok, con `--sin-referencia`: `docs/bd/huellas.json` era del 2026-11-08 y la base tenía cargas posteriores legítimas |
| P1 candidata | `semaforo_candidata_20261118191812` |
| P2 carga de lo publicado | ok, 6 690 unidades cargadas |
| P3 conciliación | ok |
| P4 regeneración desde cero | ok, misma huella |
| P5 respaldo restaurado con la misma huella | ok, `datos/reportes/bd/dev16-f1-20261118/respaldos/sql-afadf606c1a2065b/20261119T002137Z.dump` |
| P6 pruebas `-m bd` en bases desechables | 160 de 161. Falló `test_a_failed_P9_rollback_reports_the_uncertain_state`, la prueba inestable conocida desde DEV31 F6 (pendiente para el final del desarrollo por decisión del PO). Repetida con su módulo: 18 de 18 |
| P7 huellas | esquema `sql-afadf606c1a2065b`, contenido `58aced7279642b99e6b4f8fea2f1467ac1f9a2a3a26f69b01595315fe78fee8d`, reglas `008f66d8965fa3fc65dff9090e3f9a4a0fac4b548be3aff2693720cdffb3fbc6` |
| D11 | **aprobada por el PO** el 2026-11-18 |
| P8 cambio de nombre | ok; la vigente anterior quedó como `semaforo_anterior_20261118_dev16f1` (D12: no se borra) |
| P9 verificación de la base nueva | ok, las tres huellas coinciden |

La memoria del proceso se mantuvo cerca de 800 MB (vigilancia cada 2 minutos en `vigilancia-memoria.log`). El esquema y las reglas no cambiaron; solo el contenido. Las huellas nuevas están en `docs/bd/huellas.json` (commit `d611a0f`).

### Antes y después

| | Base anterior | Base vigente |
|---|---|---|
| Etiquetas `CASO001_DEV16_DESARROLLO_V2` | 34 con referencia | 39 con referencia y 1 sin referencia |
| Etiquetas del lote viejo (`CASO001_DEV16_DESARROLLO`) | 0 | 0 |
| Corridas | 5 664 | 6 636 |
| Archivos no cargables | 975 | 3 (las 3 corridas de octubre, ya con decisión `accepted_risk`) |

### Conciliación de la base vigente

`bd conciliar`: **coincide**, con 132 992 archivos y 6 636 corridas, todas recalculadas, y 0 diferencias. Cobertura: 6 693 publicadas, 6 690 cargadas, 3 excluidas con decisión, ninguna pendiente, ninguna falta y ninguna sobra. Hay 130 manifiestos de métricas 1.0.0 sin huella del protocolo (los de DEV31, ya conocidos).

Los registros de cada paso están en `datos/reportes/bd/dev16-f1-20261118/`: `preparar.log`, `p6-pruebas.log`, `cambiar.log` y `conciliar.log`.

### Quedan para decidir

- La candidata a medio armar del primer intento (`semaforo_candidata_20261118130330`) y una base desechable que quedó de una ejecución interrumpida (`semaforo_pruebas_33784_cc04b75f`). Se borran solo con la confirmación del PO.
- La prueba inestable de P9 sigue pendiente para el final del desarrollo.

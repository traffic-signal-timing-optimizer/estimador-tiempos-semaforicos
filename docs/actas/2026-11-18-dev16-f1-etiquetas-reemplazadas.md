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

Pendiente: se completa al terminar la reconstrucción y la conciliación.

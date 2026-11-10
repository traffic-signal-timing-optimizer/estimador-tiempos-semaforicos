Escrito para: el Product Owner y quien lea el acta de cierre de DEV31 (qué dos frases quedaron desfasadas y qué dicen hoy).

# Aclaraciones al cierre de DEV31 (2026-11-10)

- **Acta que se aclara:** `docs/actas/2026-11-08-dev31-cierre.md`. **No se reescribe**: la base registra la huella de las actas y el cierre quedó como estaba el 2026-11-08. Esta acta lo corrige sin tocarlo, como ya se hizo con C1.
- **Origen:** la auditoría del 2026-11-09 (sección «Baja: documentos desfasados») y la orden del Product Owner del 2026-11-10 de actualizarlos.

## 1. Diferencia entre 156 unidades y 143 corridas: aclarada

El cierre dice: «la relación entre 156 unidades y 143 corridas no está explicada en las actas». Ya lo está, desde el acta de F7 (`2026-11-08-dev31-f7-cierre.md`, hallazgo 2) y se confirma aquí. Son tres conteos distintos:

| Conteo | Cifra al 2026-11-08 | Qué cuenta |
|---|---|---|
| Carpetas de corridas | 146 | 143 cargadas + 3 de DEV00 excluidas con decisión |
| Corridas en la base (`simulacion.corridas`) | 143 | 102 del piloto + 28 de diagnóstico + 13 del plan actual con las semillas de los finalistas. Es la cifra que muestra el panel |
| Unidades publicadas de toda clase (conciliación) | 156 | 153 cargadas + 3 con decisión. Las 153 son las 143 corridas más 10 unidades que no son corridas (por la diferencia 153 − 143; entre ellas el caso, el escenario, los protocolos y la búsqueda con su etiqueta; no se desglosó una por una) |

**Hoy (2026-11-10):** 156 corridas en la base (se suman 13 de la regla C de DEC06), 167 unidades cargadas y 3 excluidas con decisión. La huella vigente es la de `docs/bd/huellas.json` (`4c4abbe5…`). Ver `docs/actas/2026-11-09-dec06-regla-c.md`, sección 6.

## 2. Renombrar el Word de la tesis: hecho

El cierre dice que el archivo sigue llamándose «… v.2.6 borrador (verificada).docx» y que el cambio de nombre espera la orden del Product Owner. Ya se renombró: la versión 2.6 es `261-2097-11-RV-PI1-TPq v.2.6.docx`. Además, desde el 2026-11-09 la tesis vigente es `TB2-261-2097-11-RV-u202018143-u201523381.docx`, contra la que se hacen todas las comparaciones.

## 3. Otros documentos puestos al día el 2026-11-10

| Documento | Qué estaba desfasado | Qué se hizo |
|---|---|---|
| `documentacion/CONTEXTO.md` | El estado consolidado del 2026-11-08 dice 130 corridas, y la lista de pendientes dice que falta renombrar el Word | Se marcó que la cifra es del 2026-11-08 (hoy 156) y que el cambio de nombre está hecho |
| `docs/actas/2026-11-05-plan-dev16.md` | Listaba DEC06 y DEC09 como abiertas | Ya tenía una nota de actualización del 2026-11-09; ahora los dos bloqueos y las dos preguntas al Product Owner dicen «resuelta», con su fecha |
| `documentacion/documentos/cambios-tesis-v2.5-a-v2.6.md` | Usaba el nombre viejo del archivo | Ahora dice el nombre actual y que la tesis vigente es TB2 |

## 4. Lo que sigue pendiente de aquel cierre

Sin cambios: D4 (restringir PostgreSQL a localhost), la prueba inestable de reconstrucción, D12 (conservar `semaforo_anterior_20261108_c2` y `_f5`) y el ensayo a escala de DEV16. El respaldo más reciente ya incluye las corridas nuevas desde el 2026-11-10 (`D:/respaldos/semaforo/sql-afadf606c1a2065b/20261110T002346Z.dump`).

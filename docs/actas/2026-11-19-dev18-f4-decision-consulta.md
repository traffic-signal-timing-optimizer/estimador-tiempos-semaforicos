Escrito para: el Product Owner (qué decidió y por qué) y el equipo técnico (qué se registró en la base).

# Acta 2026-11-19: DEV18 F4, decisión sobre una consulta no cargable

- **Tarea:** DEV18 F4 (consultas reales y carga en la base).
- **Rama:** `punto_de_retorno`. Sin push.

## Qué pasó

- La primera carga de las consultas reales (`bd cargar --sueltas`, carga `20261120T021130Z_9c949fcc`) cargó:
  - 19 de las 20 consultas;
  - los 2 paquetes corregidos de I3.
- **Una consulta quedó «no cargable»:** la consulta de prueba `DEV18-F4-otra-version`, en `derivados/consultas/caso-001/20261120T020846Z_7b3f90b7/`. Es una solicitud que dice ser de la versión 9.9.9 del caso. La consulta la rechazó correctamente como `invalid_input`.
- **Causa:** un error del cargador (commit `5fe7994`). Exigía que la solicitud y la respuesta dijeran el mismo caso y versión, cuando en esta consulta difieren justamente porque eso es lo que se rechazó.
- **Corrección:** commit `5049ecc`, con una prueba nueva.
  - La solicitud y la respuesta solo deben compartir el `request_id`.
  - Una solicitud de otro caso o versión se carga si la respuesta es `invalid_input`, con el caso de la respuesta.
- **Por qué la corrección no basta en esta base:** la base solo admite agregar filas. El archivo ya quedó registrado como no cargable y, mientras no cambie, el cargador no lo vuelve a intentar. Una segunda carga (`20261120T021500Z_74eb97dc`) lo confirma.

## Decisión del PO

El PO eligió «Decisión y repetirla» (2026-11-19):

1. **Descartar** esa consulta (`discarded`), con esta acta. Su carpeta no se borra: queda en `datos/` y en la base como «excluida con decisión», igual que las 3 corridas de DEV00.
2. **Publicar de nuevo** la misma consulta de prueba con el identificador `DEV18-F4-otra-version-b`. Con el cargador corregido, se carga.

Se descartó reconstruir la base, porque tarda horas más y exige aprobar tres huellas. También se descartó dejarla pendiente, porque la conciliación saldría incompleta.

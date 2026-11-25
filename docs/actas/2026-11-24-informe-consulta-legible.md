Escrito para: el Product Owner y el equipo técnico. Resume qué cambió en el informe de la consulta (`report query`) y por qué.

# Acta: informe de la consulta legible para quien solo conoce el cruce

**Fecha:** 2026-11-24. **Pedido del PO:** corregir las observaciones al informe de la consulta `1-trafico-de-hoy` y revisar si hace falta algo más para que lo entienda cualquier persona que conoce el cruce pero no la herramienta.

## 1. Observaciones del PO y cómo quedaron

| N.° | Observación | Cómo quedó |
|---|---|---|
| 1 | El aviso decía «no cumplía alguna regla» y «Motivo» decía «Sin avisos ni reglas incumplidas» | El texto de «Corregida» ya no afirma que se incumplió una regla. La sección «Por qué» explica el ajuste real; en esta consulta, el redondeo a segundos enteros, con el cambio más grande (0,5 s) |
| 2 | No se entendía por qué decía «Corregida» | Lo explica «Por qué», en una frase y con un ejemplo de la propia consulta |
| 3 | «—» en «Propuesta original» | Ahora dice «no lo propone: fijo del cruce» |
| 4 | Qué significa cada tramo | Columna «Qué pasa»: quién tiene verde, quién ámbar, o «todo en rojo». Además, en qué segundos del ciclo va cada tramo |
| 5 | Dónde están los tiempos sugeridos | Sección «Tiempos sugeridos», con «Duración sugerida» y «Plan actual» lado a lado |
| 6 | Rojo y ámbar por sentido | Tabla «Verde, ámbar y rojo de cada sentido» (suman el ciclo), con el verde y el rojo de hoy, y una franja de colores con la luz de cada sentido en cada tramo |
| 7 | Unidades de la demanda | Total por entrada del cruce; detalle por movimiento con los tipos de vehículo en porcentaje y una nota de qué es «vehículos por hora» y qué significa «—» |
| 8 | «Costo» confundía | Ahora es «Tiempo de cálculo», en milésimas de segundo, con la frase «No es dinero» |
| 9 | Ruta del modelo | Sección «Modelo usado», con la carpeta completa donde está guardado |
| 10 | Términos técnicos | Las huellas, la carpeta y la versión de las reglas van en un bloque plegado, «Datos técnicos» |
| 11 | Horas en UTC | Se muestran en hora de Lima |

## 2. Mejoras adicionales (revisión pedida por el PO)

- **Título con el nombre del cruce**, y la consulta y las horas en una línea debajo.
- **«En resumen»:** el ciclo y el verde de cada sentido, frente al plan actual.
- **Periodo observado y origen de la demanda**, dicho en palabras («sintética: inventada para probar la herramienta, no medida en el cruce»).
- **«Palabras de esta página»:** qué son ciclo, tramo, sentido, verde, ámbar, rojo, todo rojo, vehículos por hora, movimiento, plan actual, modelo y reglas del cruce.
- **Nombres de calles y sentidos** en lugar de los identificadores de la red (`279893869#6`, `jp_este_oeste`).
- **Números en formato peruano:** coma decimal y segundos enteros sin «,0».

## 3. Cómo se hizo sin poner el cruce en el código

- **Qué pasa en cada tramo, el ámbar y el rojo** se deducen del caso, con reglas que sirven para cualquier cruce:
  - las luces de cada tramo y los grupos de verde de `case.json`;
  - el ámbar de un sentido es el tramo que sigue a su último verde, si sus luces van en amarillo;
  - el rojo es el ciclo menos el verde y menos el ámbar.
- **Los nombres** salen de un archivo de datos nuevo y opcional, `datos/casos/caso-001/nombres.json`, junto a `case.json`.
  - No cambia ningún cálculo ni la huella del caso.
  - Sin ese archivo, la página muestra los identificadores.
- **`report query` acepta `--case`, que es opcional.**
  - Sin él, la página se arma como antes, con los identificadores, y avisa que falta el caso.
  - Con él, también compara con el plan actual que usó la consulta.
  - El informe guarda en su manifiesto las huellas del caso y de los nombres que usó.
  - Si el caso o los nombres son de otro caso o de otra versión, el comando se niega (`INPUT_SCHEMA`) y no publica nada.

Contenido de `nombres.json`, que no se sube a GitHub. Queda aquí para poder rehacerlo:

```json
{
  "schema_version": "1.0.0",
  "case_id": "caso-001",
  "case_version": "1.0.0",
  "intersection": "Av. Javier Prado con Av. Los Frutales",
  "local_time": {"label": "hora de Lima", "utc_offset_h": -5},
  "approaches": {
    "279893869#6": "Javier Prado, de este a oeste",
    "1183810724#2": "Javier Prado, de oeste a este",
    "282567283#5": "Los Frutales, de norte a sur",
    "88161175#3": "Los Frutales, de sur a norte",
    "1436359637#0": "Entrada menor (M10)",
    "1185174556": "Entrada menor (M18)",
    "563085958": "Entrada menor (M19)"
  },
  "green_groups": {
    "jp_este_oeste": "Javier Prado, de este a oeste",
    "jp_oeste_este_recto": "Javier Prado, de oeste a este (de frente)",
    "jp_oeste_este_flecha": "Javier Prado, de oeste a este (flecha de giro a la izquierda)",
    "frutales_sur": "Los Frutales, de sur a norte",
    "frutales_norte": "Los Frutales, de norte a sur"
  },
  "vehicle_classes": {"passenger": "Autos", "motorcycle": "Motos", "bus": "Buses", "truck": "Camiones"}
}
```

**Cómo se comprobaron los nombres de los grupos:**

- con el plan actual (t5 = 45 s y t5 + t6 + t7 = 60 s), contra lo registrado: Los Frutales de sur a norte 45 s, y de norte a sur 60 s;
- con las luces: el grupo `frutales_sur` mueve M06 a M09, que entran por el sur.

## 4. Comprobación

- Se rehízo el informe de la consulta `DEMO-1-trafico-de-hoy` de la demostración.
  - Los verdes, el ámbar y el rojo de cada sentido suman el ciclo: 229 s, y 206 s en el plan actual.
  - Los totales por entrada suman 4 550 veh/h.
- Pruebas automáticas:
  - una nueva, con un caso de prueba y sus nombres;
  - otra que comprueba que se niegan los nombres de otro caso;
  - las de la vista, adaptadas al formato nuevo.
- El manual de la demostración (`docs/manuales/demo-asesor.md`) usa `--case` y explica cada sección nueva.

## 5. Sin tocar

- Ni el modelo, ni las reglas, ni las consultas ya publicadas, ni la base de datos.
- Los informes anteriores quedan como estaban. Los nuevos se publican en carpetas nuevas.

Escrito para: el Product Owner, que revisa lo hecho en DEV22 F1 antes de ordenar F2.

# Acta 2026-11-21: DEV22 · F1 (comandos de datos de campo)

**Orden del PO:** «si, sigue con F1» (2026-11-21).

**Qué es F1 (plan de F0, sección 5):**
- los comandos `data prepare` y `data quality`;
- la publicación de la tabla normalizada;
- el comando del inventario de videos, con huella y cobertura;
- las planillas y el instructivo.

A eso se sumó lo que pidieron las respuestas del PO (secciones 9 y 10 del acta de F0):
- leer la planilla por pares de líneas L1 a L8 y repartir cada par entre sus carriles;
- rechazar los pares que no existen;
- dejar fuera las calles laterales.

**F1 no usa datos de campo:** todas las pruebas son con números inventados y con una réplica del caso.

## 1. Qué se hizo

| Pieza | Qué hace | Dónde |
|---|---|---|
| Conteo de campo del caso | Dice qué acceso es cada línea de entrada (L1, L3, L5 y L7) y qué salida es cada línea de salida (L2, L4, L6 y L8). Dice también que M10, M18 y M19 no se cuentan y que el reparto es en partes iguales. **Es un dato del caso, no del código:** otro cruce trae el suyo | `datos/casos/caso-001/conteo_de_campo.json`; reglas COUNT-S01 a S03 y COUNT-C01 a C03 en `src/semaforo/dominio/field_count.py` |
| Lectura por pares | Valida la planilla del software con las mismas reglas que DEV04. Una fila mala rechaza el archivo entero y se listan todas. Un par que el caso no tiene es un error de conteo. Después reparte cada par entre los carriles de sus movimientos | `src/semaforo/datos/pair_counts.py` |
| Movimientos no contados | La normalización, la calidad y la cobertura ya no esperan M10, M18 ni M19. Así los periodos no quedan «incompletos» por ellos. Cada reporte los nombra, y la vista Datos los muestra como límite de los datos | `normalizer.py`, `quality.py`, `coverage.py`, `quality_report.py`, `report_data_view.py` |
| `data prepare` | Publica la tabla por movimiento, en el formato de DEV04, que vuelve a entrar por el importador. Publica también los periodos normalizados (veh/h y composición) y un manifiesto con la huella del archivo original, la regla de reparto y la huella del conteo de campo. **Cierra la desviación de DEV04:** la tabla normalizada ahora se publica | `src/semaforo/app/data_commands.py`, en `derivados/aforos/<caso>/` |
| `data quality` | Compara el conteo con su control, con cualquiera de los dos formatos, y publica el reporte de calidad de DEV05. Informa y no excluye sola (D9) | Igual, en `derivados/calidad/<caso>/` |
| `data videos` | Valida la planilla de inventario y calcula la huella de cada video **sin decodificarlo ni copiarlo**. Informa los videos repetidos, los solapes, los huecos, los segundos por acceso, los accesos que ningún video muestra completos y los ciclos medibles. **Se niega si la carpeta de videos está dentro del proyecto.** No publica la carpeta ni las notas libres | `src/semaforo/app/video_commands.py` y `src/semaforo/datos/video_inventory.py`, en `derivados/videos/<caso>/` |
| Línea de comandos | Grupo `data`, con `prepare`, `quality` y `videos`. Si una planilla tiene problemas, la salida de errores dice cada uno con su línea, por ejemplo «- línea 5 linea_salida: …» | `src/semaforo/cli/data_comandos.py` y `src/semaforo/app/issue_lines.py` |
| Exportación | Un caso exportado lleva su conteo de campo, leído y verificado antes | `src/semaforo/app/export_commands.py` |
| Instructivo | Paso a paso para el PO: inventario, conteo, planilla y control | `docs/manuales/aforos-de-campo.md` |

## 2. Hallazgo: Excel en español guarda el CSV con punto y coma

Se llenó una copia de cada planilla con números de prueba y se guardó con **tu Excel**, como «CSV UTF-8 (delimitado por comas)». Excel escribió **punto y coma**, no coma, por la configuración regional en español. La herramienta, tal como estaba en DEV04, habría rechazado tu archivo.

**Corrección:** el lector toma como separador el signo que más aparece en el encabezado, coma o punto y coma. Sirve para todos los formatos de aforos y para el inventario. Quedó escrito en el diseño técnico y tiene pruebas.

**Prueba de punta a punta con los archivos que guardó Excel:**
- `data prepare` aceptó la planilla de aforos: 1 periodo completo.
- `data videos` aceptó el inventario.
- **El reparto por carril de la herramienta coincide fila por fila con la vista previa de la hoja «Resumen»:** 80 de 80 filas.

## 3. Pruebas

- **Pruebas nuevas:** 40, en `tests/unit/test_dev22_conteo_campo.py` y `tests/unit/test_dev22_videos.py`.
  - Reparto: 10 en 3 da 4, 3 y 3; siempre suma el total.
  - Las 11 parejas confirmadas.
  - Los cuatro pares inexistentes se rechazan: el giro prohibido, dos vueltas en U y una salida usada como entrada.
  - Un archivo con varios errores se rechaza entero y los lista todos.
  - Un par que falta deja el periodo incompleto, nunca en cero.
  - Lo publicado vuelve a entrar por el importador de DEV04.
  - Los códigos que Excel podría ejecutar (`=`, `+`, `-`, `@`) se rechazan.
  - Los videos dentro del proyecto se rechazan.
  - Las notas privadas y la carpeta de los videos no se publican, y los enlaces no se siguen.
  - Se leen los CSV con punto y coma o con coma.
- **Portabilidad:** las pruebas usan una réplica del caso en `tests/fixtures/dev22/`, porque `datos/` no va a git. Una prueba extra compara la réplica con el archivo real, cuando este existe.
- **Una prueba anterior se cambió a propósito.** `test_scenario_commands.py` fijaba que los problemas de una planilla de aforos **no** se listaran. Ahora se listan con su línea, porque el PO necesita saber qué corregir.
- **Batería `tests/unit` y `tests/security`:** 5 675 pasan y 1 se omite (la de siempre en Windows), en 6 min. Registro en `datos/evidencia/dev22-f1/puerta_codigo.log`. Las pruebas cambiadas después (la réplica del caso) se volvieron a correr: 106 de 106.
- **Integración y punta a punta:** `tests/integration/test_base_sintetica_sumo.py` y `tests/e2e`, 57 de 57.
- **Revisión de código:** ruff y pyright sin errores en todo el proyecto.

## 4. Lo que queda abierto

1. **De conteo a video:** cada conteo lleva el código del video (`source_id`), y el inventario da la huella de ese video. Comprobar que cada código de los aforos esté en el inventario se hará en F4, al importar los datos reales.
2. **Videos que cruzan la medianoche:** el inventario los rechaza, porque el fin debe ser posterior al inicio el mismo día. Si llega uno, se parte en dos filas.
3. **La base de datos todavía no carga aforos, calidad ni inventario.** Corresponde a F4 (D10), con una reconstrucción y tu aprobación de las huellas.

## 5. Inspección al cerrar F1

- **Contra el plan de F0 y sus secciones 8 a 10:** están los tres comandos, la tabla publicada, la huella sin decodificar, la carpeta fuera del proyecto, los pares por líneas, el reparto D11, los pares inexistentes como error y las calles laterales fuera.
- **Contra el caso:** los 11 pares y sus carriles coinciden con la hoja «Pares» de la planilla y con las líneas que confirmaste.
- **Contra las reglas del proyecto:**
  - Nada de Frutales en el código: las líneas están en el archivo del caso.
  - La línea de comandos solo usa la capa de aplicación (`test_arquitectura`).
  - No se borró nada.
  - La base no se tocó.

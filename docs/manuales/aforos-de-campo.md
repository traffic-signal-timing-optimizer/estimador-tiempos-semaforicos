Escrito para: el Product Owner, que procesa los videos y llena las planillas (DEV22).

# Aforos de campo: paso a paso

Este instructivo explica qué haces tú y qué hace la herramienta, desde que tienes un video hasta que sus conteos quedan listos para SUMO. Las dos planillas están en `docs/plantillas/dev22/`.

## Lo que nunca se hace

- **Los videos no entran al proyecto.** Se quedan en su carpeta, fuera de la carpeta del proyecto, porque muestran personas y placas (Ley N.° 29733).
- La herramienta solo lee los bytes de cada video para calcular su huella, una especie de «DNI» del archivo que cambia si se cambia un solo byte. No lo abre, no lo copia y no guarda la carpeta donde está.
- Si alguien pone la carpeta de videos dentro del proyecto, la herramienta **se niega a trabajar**.

## Paso 1: anotar cada video en el inventario

1. Abre `inventario_videos.xlsx`, hoja «Videos».
2. Escribe una fila por video:
   - un código corto (V01, V02…);
   - el nombre del archivo, sin la carpeta;
   - la fecha y las horas de inicio y de fin **del tráfico grabado**;
   - qué accesos se ven («sí», «parcial» o «no»);
   - si se ve el semáforo.
3. Borra la fila gris de ejemplo.
4. Guarda la hoja «Videos» como **«CSV UTF-8 (delimitado por comas)»**.
5. Pásame ese CSV y dime en qué carpeta están los videos. Yo ejecuto:

   `python -m semaforo data videos --case datos/casos/caso-001/case.json --inventory <inventario.csv> --videos <carpeta de los videos>`

**Lo que obtienes:**
- La huella de cada video.
- Los videos repetidos (el mismo archivo dos veces).
- Los videos que se solapan en el tiempo y los huecos entre videos del mismo día.
- Qué accesos no se ven completos en ningún video.
- Cuántos ciclos del semáforo se pueden medir en cada video.

Con eso se planifica qué días sirven para ajustar SUMO y cuáles se reservan para comprobarlo (F2).

**Si algo está mal**, la herramienta no publica nada y dice la línea y la columna de cada problema. Por ejemplo: «línea 3 hora_fin: la hora de fin debe ser posterior al inicio».

## Paso 2: contar con el software de video

1. En el software, usa las líneas L1 a L8 tal como las marcaste sobre la imagen del dron. Están en la hoja «Líneas» de `aforos_frutales.xlsx` y en `datos/casos/caso-001/conteo_de_campo.json`.
2. Cuenta en periodos de **15 minutos**.

## Paso 3: pasar los conteos a la planilla

1. Abre `aforos_frutales.xlsx`, hoja «Conteos».
2. Cada periodo tiene **44 filas**: 11 recorridos por 4 clases. Copia el bloque entero para cada periodo nuevo.
3. Escribe:
   - el código del periodo, por ejemplo V01-0745: solo letras, números, punto, dos puntos, guion y guion bajo;
   - el código del video, el mismo del inventario;
   - el inicio y el fin, exactamente así: `2026-11-05T07:45:00-05:00`;
   - el número que da el software.
4. **Cero no es lo mismo que «no se pudo contar»:**
   - Si no pasó ningún vehículo, escribe 0.
   - Si un recorrido no se pudo contar, **borra sus filas de ese periodo**. Ese periodo quedará «incompleto» y no se usará, pero se informa.
5. Revisa la hoja «Resumen». La columna «conteos vacíos» debe quedar en 0.
6. Guarda la hoja «Conteos» como **«CSV UTF-8 (delimitado por comas)»** y pásamela. Yo ejecuto:

   `python -m semaforo data prepare --case datos/casos/caso-001/case.json --counts <conteos.csv>`

**Qué hace la herramienta con tu planilla:**
- Reparte cada recorrido entre sus carriles en partes iguales. El vehículo que sobra va primero al carril de la derecha: 10 vehículos en 3 carriles quedan en 4, 3 y 3 (D11).
- Calcula el flujo por hora y la proporción de cada clase.
- Guarda todo con la huella de tu archivo, así cada número se puede seguir hasta tu planilla.

**Qué rechaza:**
- Un recorrido que no existe, como una vuelta en U o el giro prohibido de Javier Prado de este a oeste hacia Frutales sur. Es un error de conteo, y la herramienta dice en qué línea está.
- Un conteo vacío, decimal o negativo.
- Una fila repetida.
- Un periodo cuyas filas tienen horas distintas.

Las calles laterales (M10, M18 y M19) no se cuentan. La herramienta no las pide, y cada reporte las nombra como un límite de los datos.

## Paso 4: el conteo de control

Otra persona, o tú en otro momento sin mirar el primer conteo, vuelve a contar algunos periodos. Va en otra planilla igual, con otro código de video, por ejemplo `CONTROL-MANUAL-V01`. Yo ejecuto:

`python -m semaforo data quality --case datos/casos/caso-001/case.json --counts <conteos.csv> --control <control.csv>`

**El reporte de calidad dice:**
- el error de cada recorrido y clase;
- la parte del tiempo que quedó cubierta;
- qué falta.

La herramienta **informa y no excluye sola**. Las exclusiones las decides tú con el reporte a la vista (D9). Además, `report data` lo muestra como página.

## Paso 5: el plan del semáforo medido en el video

1. En `aforos_frutales.xlsx`, hoja «Plan observado», anota cada ciclo: el código del video, el número de ciclo y el grupo de verde (la lista está a la derecha de la tabla).
2. Anota el inicio y el fin del verde con el reloj del video, así: `00:03:15`.
3. Mide **al menos 5 ciclos seguidos** por video.
4. Guarda la hoja como CSV y pásamela. Yo ejecuto:

   `python -m semaforo data plan --case datos/casos/caso-001/case.json --plan <plan.csv> --program datos/derivados/programas/caso-001/<programa vigente>`

**Lo que obtienes:**
- el ciclo y el verde medidos, con su promedio, mínimo y máximo;
- la diferencia con el programa que se supone hoy (DEV03);
- un aviso si algo sale de los límites del caso o si un video tiene menos de 5 ciclos.

## Qué decido yo con valores por defecto (se pueden corregir)

Mientras no haya videos, el PO pidió usar las propuestas de DEV22 y corregirlas después:

- **Control:** se recuenta el 10 % de los periodos completos, con un mínimo de 2, elegidos al azar con una semilla fija (`data control`).
- **Días:**
  - 1 de cada 3 días va a comprobación, por separado en laborables y fines de semana.
  - La herramienta solo lo propone (`data days-propose`). Tú lo apruebas tal cual o con un CSV corregido (`fecha;grupo`) y entonces se congela (`data days-freeze`).
  - Ningún día puede quedar en los dos grupos: la herramienta lo rechaza.
  - Los feriados todavía no se distinguen de los días laborables: si hay alguno, corrígelo en el CSV.
- **Medidas de la red:** `datos/casos/caso-001/medidas_de_campo.json` tiene las medidas que diste en DEV14, todas «por confirmar»: Javier Prado 800 m y 750 m, Frutales 1,3 km. Falta saber cómo y desde dónde se midieron. `data measures` las publica junto a la diferencia con la red. La red no se cambia en DEV22.

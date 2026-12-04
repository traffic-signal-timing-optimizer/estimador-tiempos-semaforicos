Escrito para: el Product Owner, que hará la demostración a mano frente al asesor. Asume que el proyecto ya funciona en esta laptop. No hace falta saber programar: cada comando se copia y se pega tal cual.

# Manual: demostración del estimador al asesor (con el resultado de la prueba final)

**Versión del manual:** 2026-12-03, para la versión `v0.1.0` con el modelo de DEV26 activo. Reemplaza a la versión de DEV25, que mostraba el XGBoost de DEV16.

## 1. Qué se demuestra

**Mensaje en una frase:**

> «Le doy al modelo cuántos vehículos llegan por cada movimiento del cruce Javier Prado con Los Frutales, y en milésimas de segundo me devuelve un plan de semáforo completo que cumple las reglas del cruce. En el simulador, ese plan hace esperar a cada vehículo 17,5 segundos menos que el plan actual.»

| | Qué es | Dónde se ve |
|---|---|---|
| **Insumo (lo que entra)** | Una **solicitud**: la demanda de 15 minutos, en vehículos por hora, para cada uno de los 23 movimientos del cruce (M01 a M23), con la proporción de autos, motos, buses y camiones | Un archivo de texto, por ejemplo `datos\demo-asesor-dev26\solicitudes\1-dia-tipico.json` |
| **Proceso** | El modelo ganador de la prueba final, un **clasificador de planes**, mira la demanda y **elige el mejor plan entre 41 planes ya probados en el simulador**. Después, las reglas del cruce lo revisan: mínimos y máximos, ámbares y rojos fijos, ciclo de 120 a 240 s. **No se abre SUMO** | La pantalla de PowerShell |
| **Resultado (lo que sale)** | Una **respuesta**: el estado (aceptada, corregida o rechazada), el ciclo, la duración de los 9 tramos, el verde de cada sentido y los avisos. Además, un informe que se abre en el navegador | En pantalla y en el informe HTML |
| **¿Sirve el plan?** | Se midió aparte, en la **prueba final (DEV26)**: 22 escenarios que el modelo nunca vio, 13 semillas cada uno, 1 027 simulaciones sin fallas | Informe de la prueba final (paso 6) |

**Tiempo de la demostración:** unos 20 minutos.

## 2. Lo que hay que decirle al asesor con honestidad

Conviene decirlo al empezar, en vez de esperar a que pregunte:

1. **Los datos son sintéticos.** La demanda sale del supuesto del PO del 31 de octubre de 2026 y de sus variaciones. Los videos todavía no se procesan.
2. **SUMO todavía no está calibrado** con datos reales. Los números valen para el cruce simulado, no todavía para el real.
3. **La prueba final se corrió una sola vez,** con escenarios guardados aparte desde el principio. No se ajustó nada después de ver el resultado.
4. **Lo que se cumplió y lo que no** (metas de la tesis):

| Indicador | Meta | Resultado | ¿Cumple? |
|---|---|---|---|
| I10 Planes que cumplen las reglas del cruce | ≥ 95 % | 100 % (22 de 22, sin corregir) | Sí |
| I11 Menos demora que el plan actual | ≥ 10 % | **26,6 %** (65,9 → 48,4 s por vehículo) | Sí |
| I12 Cercanía al mejor plan encontrado con el simulador | ≤ 5 % | 6,9 % por detrás | **No** |
| I13 Diferencia de tiempos con ese mejor plan | ≤ 5 s | Ciclo 11,3 s | **No** |
| I14 Rapidez frente a buscar en el simulador | ≥ 100 veces | **unas 4 900 veces** | Sí |
| I15 Colas y detenciones | No peor que el plan actual ni que Webster | Frente al plan actual: cola −27,8 %, detenciones −13,0 %. Webster no aplica en este cruce | En parte |

5. **El modelo y un plan fijo empatan casi siempre.** El modelo eligió el mismo plan de 193 s en 18 de los 22 escenarios. Ese plan es también la «mediana» (el plan que sirve en promedio). **Solo cambia de plan cuando Los Frutales viene cargado o el tráfico es muy bajo**, y ahí gana de 4 a 8 s por vehículo. La mejora grande viene de dejar el plan actual.

## 3. Antes de la reunión (5 minutos)

1. Cierra SUMO y otros programas pesados. La demostración no necesita SUMO.
2. Abre **PowerShell**: menú Inicio, escribe `PowerShell` y pulsa Enter.
3. **Copia y pega este bloque completo** y pulsa Enter:

```powershell
cd "D:\UPC\2026_01\Proyecto_de_investigacion_1\desarrollo\estimador-tiempos-semaforicos"
$env:PYTHONIOENCODING = "utf-8"
$py = ".venv\Scripts\python.exe"
$demo = "datos\demo-asesor-dev26"
$caso = "datos\casos\caso-001\case.json"
$vigente = "$demo\derivados\programas\caso-001\20261031T041338Z_63437585"
function Pedir-Plan($nombre) {
    $id = "DEMO-$nombre-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    New-Item -ItemType Directory -Force "$demo\enviadas" | Out-Null
    $archivo = "$demo\enviadas\$id.json"
    (Get-Content "$demo\solicitudes\$nombre.json" -Raw) -replace '"request_id": "[^"]*"', "`"request_id`": `"$id`"" | Set-Content -Encoding utf8 $archivo
    & $py -m semaforo plan estimate --request $archivo --case $caso --current-program $vigente --workspace $demo | Out-Null
}
function Ver-Informe {
    $consulta = (Get-ChildItem "$demo\derivados\consultas\caso-001" | Sort-Object Name | Select-Object -Last 1).FullName
    & $py -m semaforo report query --query $consulta --case $caso --workspace $demo | Out-Null
    $informe = (Get-ChildItem "$demo\reportes\informes\consulta\caso-001" | Sort-Object Name | Select-Object -Last 1).FullName
    Start-Process "$informe\index.html"
}
& $py -m semaforo model active --case $caso --workspace $demo | Out-Null
Get-ChildItem "$demo\solicitudes" | Select-Object Name
```

**Debe aparecer:**

```
Modelo activo: bundle-xgboost-plan-86fa58fd9fc8687a (borrador: no está congelado)
Anterior: ninguno

Name
----
1-dia-tipico.json
2-punta-manana-saturada.json
3-frutales-cargado.json
4-frutales-tranquilo.json
5-demanda-imposible.json
```

«Borrador» quiere decir que el paquete del modelo no se marcó como congelado en su archivo. Quedó congelado de otra forma: con el hito de la prueba final, registrado en la base de datos. Si el asesor pregunta, esa es la respuesta.

Si no aparece o sale un error, ve a la sección 9.

**Qué hacen `Pedir-Plan` y `Ver-Informe`:**

- **`Pedir-Plan`** le pone a la solicitud un nombre nuevo con la fecha y la hora, porque la herramienta no acepta dos consultas con el mismo nombre. Después ejecuta el comando real, `semaforo plan estimate`, con el modelo activo.
- **`Ver-Informe`** arma el informe de la última consulta y lo abre en el navegador.

> **Importante:** si cierras PowerShell, al abrirlo de nuevo hay que volver a pegar este bloque.

**Por qué una carpeta aparte (`datos\demo-asesor-dev26`):** tiene una copia del modelo activo, de la mediana y del plan actual. Las consultas de la demostración se guardan ahí y no se mezclan con los resultados del proyecto ni con la base de datos.

## 4. Las solicitudes de la demostración

Son **4 escenarios de la prueba final**, los mismos que se simularon en DEV26, más una solicitud imposible. Así, cada plan que se pide en vivo tiene su resultado medido en el simulador.

| Solicitud | Qué representa | Javier Prado E→O | Javier Prado O→E | Los Frutales N→S | Los Frutales S→N | Total (veh/h) |
|---|---|---|---|---|---|---|
| 1. Día típico | El supuesto base, al 70 % | 1 644 | 1 612 | 344 | 130 | 3 730 |
| 2. Punta de la mañana saturada | Mucho Javier Prado de este a oeste, al 90 % | 2 553 | 1 668 | 419 | 170 | 4 811 |
| 3. Los Frutales cargado | Los Frutales reforzado, al 100 % | 2 130 | 2 182 | 710 | 280 | 5 302 |
| 4. Los Frutales, hora tranquila | Los Frutales reforzado, al 35 % | 755 | 744 | 248 | 99 | 1 846 |
| 5. Demanda imposible | 9 999 veh/h en M01 | — | — | — | — | — |

## 5. Paso a paso de la demostración

### Paso 1. Mostrar el insumo

```powershell
notepad "$demo\solicitudes\1-dia-tipico.json"
```

**Qué explicar mientras está abierto:**

- `case_id` y `case_version`: para qué cruce y qué versión de su descripción es la solicitud. Si no coinciden con el caso, se rechaza.
- `origin`: `synthetic`, es decir, demanda inventada para probar.
- `observation_start` y `observation_end`: el periodo de 15 minutos.
- `demand`: una fila por movimiento.
  - `movement_id`: el movimiento, por ejemplo M01;
  - `flow_vph`: cuántos vehículos por hora hacen ese movimiento;
  - `composition`: qué parte son autos (`passenger`), motos (`motorcycle`), buses (`bus`) y camiones (`truck`). Suma 1.

**Cómo se agrupan los 23 movimientos:**

| Movimientos | Por dónde entran |
|---|---|
| M01 a M05 | Javier Prado, de este a oeste |
| M11 a M17 | Javier Prado, de oeste a este |
| M20 a M23 | Los Frutales, de norte a sur |
| M06 a M09 | Los Frutales, de sur a norte |
| M10, M18 y M19 | Entradas menores; en estas solicitudes van en 0 |

Cierra el Bloc de notas **sin guardar cambios**.

### Paso 2. Pedirle al modelo el plan del día típico

```powershell
Pedir-Plan "1-dia-tipico"
```

**Debe salir:**

```
Consulta DEMO-1-dia-tipico-<fecha>-<hora>: accepted (modelo bundle-xgboost-plan-86fa58fd9fc8687a)
Ciclo 193 s; verdes: jp_este_oeste 100 s, jp_oeste_este_recto 139 s, jp_oeste_este_flecha 34 s, frutales_sur 25 s, frutales_norte 40 s
Carpeta: ...\datos\demo-asesor-dev26\derivados\consultas\caso-001\<fecha>_<código>
```

**Qué explicar:**

- **`accepted` (aceptada):** el plan elegido ya cumple todas las reglas del cruce. Si las reglas lo hubieran tenido que ajustar, diría `corrected`.
- **El ciclo:** 193 s, la vuelta completa del semáforo. El plan actual tiene 206 s.
- **Los verdes de cada sentido:**
  - Javier Prado de este a oeste: 100 s;
  - Javier Prado de oeste a este: 139 s de frente, de los cuales 34 s con la flecha de giro;
  - Los Frutales: 25 s de sur a norte y 40 s de norte a sur.

### Paso 3. Abrir el informe de la consulta

```powershell
Ver-Informe
```

Se abre una página escrita para alguien que conoce el cruce pero no la herramienta. Recórrela de arriba abajo:

1. **Título y estado:** «Aceptada tal cual».
2. **Por qué:** en esta solicitud, el plan ya cumplía todo.
3. **En resumen:** el ciclo y el verde de cada sentido, al lado de lo que da hoy el plan actual. Es lo primero que conviene leer en voz alta.
4. **Tiempos sugeridos:** la tabla tramo por tramo. Los tramos de ámbar y de todo rojo dicen «no lo propone: fijo del cruce».
5. **Verde, ámbar y rojo de cada sentido:** una tabla y una franja de colores, de izquierda a derecha.
6. **Demanda pedida:** el total por entrada del cruce y el detalle por movimiento.
7. **Tiempo de cálculo:** unas 3 a 8 milésimas de segundo.
8. **Modelo usado** y **Datos técnicos**, plegados.
9. **Palabras de esta página:** qué significan ciclo, tramo, ámbar y las demás.

La página aclara que una consulta **no dice cuánto esperarán los vehículos**, porque no se simula. Eso se ve en el paso 6.

**Si el asesor pregunta por la columna «Lo que propuso el modelo»:** este modelo no calcula cada tramo por separado. Elige un plan entero de una lista de 41 planes ya probados en el simulador. Por eso sus tiempos ya vienen en segundos enteros y dentro de las reglas.

### Paso 4. Cambiar la demanda y ver qué hace el modelo

Pide las otras tres solicitudes. Después de cada una puedes escribir `Ver-Informe`.

```powershell
Pedir-Plan "2-punta-manana-saturada"
```

```powershell
Pedir-Plan "3-frutales-cargado"
```

```powershell
Pedir-Plan "4-frutales-tranquilo"
```

**Lo que debe salir.** Esta tabla se puede mostrar directamente:

| Solicitud | **Ciclo** | t1 (JP) | t3 (flecha) | t5 (Frutales) | t7 (Frutales N→S) | Aviso |
|---|---|---|---|---|---|---|
| Plan actual del cruce | **206 s** | 82 | 45 | 45 | 10 | — |
| 1. Día típico | **193 s** | 100 | 34 | 25 | 10 | ninguno |
| 2. Punta de la mañana saturada | **193 s** | 100 | 34 | 25 | 10 | ninguno |
| 3. Los Frutales cargado | **172 s** | 72 | 35 | 33 | 8 | fuera de lo aprendido |
| 4. Los Frutales, hora tranquila | **121 s** | 34 | 24 | 34 | 5 | fuera de lo aprendido |

**Qué explicar:**

- **Con el día típico y con la punta de la mañana, el modelo elige el mismo plan.** No es un error: en el simulador, ese plan de 193 s resultó el mejor para casi toda la demanda de Javier Prado. Es lo mismo que haría un plan fijo bien elegido.
- **Cuando Los Frutales viene cargado, el modelo cambia de plan:** acorta Javier Prado (t1 de 100 a 72 s), le da más verde a Los Frutales (t5 de 25 a 33 s) y el ciclo baja a 172 s.
- **Con poco tráfico, el ciclo baja a 121 s,** casi el mínimo permitido (120 s): con menos vehículos, las vueltas cortas hacen esperar menos.
- **El aviso «fuera de lo aprendido»** (`FUERA_DE_LO_APRENDIDO`) aparece en las solicitudes 3 y 4: algunos movimientos piden más o menos vehículos de los que el modelo vio al aprender. La línea dice cuáles, por ejemplo `M06.flow_vph`. **El plan se entrega igual, pero avisa que es menos confiable.** En el paso 6 se ve que, en estos dos escenarios, el plan elegido fue de todos modos tan bueno como el mejor que encontró el simulador.

### Paso 5. Mostrar que no responde cualquier cosa

```powershell
Pedir-Plan "5-demanda-imposible"
```

**Debe salir:**

```
Consulta DEMO-5-demanda-imposible-<fecha>-<hora>: out_of_domain (...)
- OUT_OF_DOMAIN: el flujo 9999.0 veh/h de «M01» queda fuera de los límites del caso: de 0.0 a 3600.0 veh/h
```

**Qué explicar:** si la demanda está fuera de lo que el cruce admite, la herramienta **no inventa un plan**. Dice por qué la rechaza, y la consulta igual queda registrada.

**Diferencia con el paso 4:**
- «fuera de lo aprendido» es un aviso: el plan se entrega;
- «fuera de lo que el cruce admite» es un rechazo: no hay plan.

### Paso 6. Mostrar si los planes del modelo son mejores: la prueba final

Esto ya se simuló en SUMO en DEV26. Solo se abre el informe que existe:

```powershell
Start-Process "datos\reportes\comparaciones\caso-001\20261201T205703Z_9ad046a1\informe.html"
```

**Qué es:** 22 escenarios que el modelo nunca vio, con 13 semillas cada uno. Son 1 027 simulaciones, todas terminadas. En la página, baja hasta **«Diferencias en el total»**. Las tres primeras filas («estimador − plan vigente») son el resultado principal:

| Modelo frente a | Diferencia de demora por vehículo | Intervalo del 95 % | Lectura |
|---|---|---|---|
| **Plan actual del cruce** | **−17,5 s** | −36,0 a −6,3 | El modelo hace esperar menos; el intervalo queda entero por debajo de cero |
| Mediana (un plan fijo bien elegido) | −1,2 s | −3,0 a 0,0 | No se distingue: casi siempre es el mismo plan |
| Mejor plan encontrado con el simulador | +3,1 s | +0,7 a +6,5 | El modelo queda un poco por detrás |

El estimador también tiene **menos cola** (−11,2 vehículos) y **menos detenciones** que el plan actual.

**Los mismos escenarios de la demostración, medidos en el simulador** (demora promedio por vehículo, en segundos; menos es mejor):

| Escenario de la demostración | Plan del modelo | Plan actual | Mediana | Mejor plan del simulador |
|---|---|---|---|---|
| 1. Día típico | **42,7** | 52,8 | 42,7 | 42,7 |
| 2. Punta de la mañana saturada | **56,7** | **166,1** | 56,7 | 56,7 |
| 3. Los Frutales cargado | **64,7** | 80,2 | 79,4 | 64,7 |
| 4. Los Frutales, hora tranquila | **36,3** | 50,4 | 39,5 | 36,3 |

**Qué explicar:**

- **En los cuatro, el modelo iguala al mejor plan que encontró el simulador.**
- **En la punta saturada, el plan actual colapsa:** 166 s de espera por vehículo, contra 57 s con el modelo. Esa familia infla el promedio. Sin ella, la ventaja típica es de unos 9 s por vehículo.
- **En Los Frutales cargado y en la hora tranquila, el modelo le gana a la mediana** (15 y 3 s menos): ahí es donde adaptar el plan a la demanda sirve.
- **No siempre gana.** En la punta de la tarde más cargada (escenario `P3-N100-V02`), el modelo demora 73,1 s y el plan actual 62,1 s. Es la única familia en que pierde contra el plan actual. Por eso no se cumplen I12 e I13: el modelo no se acerca lo suficiente al mejor plan en la punta de la tarde alta.
- **La rapidez:** el simulador necesita unos 23 minutos de simulaciones por escenario para encontrar el mejor plan. El modelo responde en 0,28 s contando la verificación: unas 4 900 veces más rápido.
- **Webster** no aplica: su fórmula da ciclos de 45 a 103 s, y el cruce solo admite de 120 a 240 s.

### Paso 7 (opcional). Que el asesor proponga su propia demanda

1. Haz una copia de una solicitud con otro nombre:

   ```powershell
   Copy-Item "$demo\solicitudes\1-dia-tipico.json" "$demo\solicitudes\6-asesor.json"
   notepad "$demo\solicitudes\6-asesor.json"
   ```

2. En el Bloc de notas, cambia **solo** algunos `flow_vph`. Por ejemplo, duplica M20 a M23 (Los Frutales de norte a sur).

   No borres comas ni comillas. Guarda con Ctrl+G (o Ctrl+S) y cierra.
3. Ejecuta `Pedir-Plan "6-asesor"` y después `Ver-Informe`.

**Qué esperar:** cada movimiento debe quedar entre 0 y 3 600 veh/h. Si la demanda es muy distinta de los ejemplos, sale el aviso «fuera de lo aprendido». **No se sabe cuánto esperarían los vehículos con ese plan** hasta simularlo: eso no se hace en la reunión.

### Paso 8 (opcional). El panel de resultados

El panel muestra, en una página sin internet, los datos de entrada, las simulaciones guardadas en la base, la comparación con el plan actual y el avance del proyecto:

```powershell
$panel = (Get-ChildItem "datos\reportes\panel" | Sort-Object Name | Select-Object -Last 1).FullName
Start-Process "$panel\index.html"
```

Muéstralo solo si el asesor quiere ver de dónde salen los datos.

- **Inicio:** qué se investiga y el avance de cada fase, con su acta.
- **Evaluación final:** el resultado de la prueba final, con las mismas cifras del paso 6, y los cuatro hitos de congelamiento.
- **Evidencia:** dirá «Esta comprobación es de otra versión de la base». Es cierto: la comprobación completa de la base (`bd evidencia`) es del 10 de noviembre, porque con más de 20 000 simulaciones tarda demasiado. La verificación de huellas (`bd verificar`) sí se hizo el 2 de diciembre: 42 076 archivos revisados, ninguno cambió. Consta en `docs\auditorias\2026-12-02-auditoria-demo-datos-sinteticos.md`.

## 6. Resumen para la diapositiva o la pizarra

```
INSUMO                         PROCESO (sin SUMO, milésimas de s)         RESULTADO
Demanda de 15 min:      →      1. Revisa la solicitud y los límites  →    Estado: aceptada / corregida / rechazada
23 movimientos (veh/h)         2. El modelo elige el mejor de 41          Ciclo (s)
+ composición                     planes ya probados en el simulador      Duración de los 9 tramos
  (auto, moto, bus,            3. Las reglas del cruce lo revisan:        Verde por sentido
   camión)                        mínimos, máximos, ámbares fijos,        Avisos e informe HTML
                                  ciclo de 120 a 240 s
```

Y aparte: **el beneficio se midió simulando en SUMO, en la prueba final**:

- −17,5 s por vehículo frente al plan actual (26,6 % menos);
- todos los planes cumplen las reglas;
- unas 4 900 veces más rápido que buscar en el simulador.

## 7. Dónde quedan los archivos

| Qué | Dónde |
|---|---|
| Solicitudes de la demostración | `datos\demo-asesor-dev26\solicitudes\` |
| Copia de cada solicitud enviada, con su nombre nuevo | `datos\demo-asesor-dev26\enviadas\` |
| Cada consulta: `solicitud.json`, `respuesta.json` y `manifiesto.json` | `datos\demo-asesor-dev26\derivados\consultas\caso-001\<fecha>_<código>\` |
| Informes de las consultas | `datos\demo-asesor-dev26\reportes\informes\consulta\caso-001\<fecha>_<código>\index.html` |
| Informe de la prueba final | `datos\reportes\comparaciones\caso-001\20261201T205703Z_9ad046a1\informe.html` |
| Acta con el resultado y los indicadores | `docs\actas\2026-12-01-dev26-resultado.md` |
| Panel de resultados | `datos\reportes\panel\<fecha>\index.html` |

Todo lo de `datos\` **no se sube a GitHub**. La carpeta `demo-asesor-dev26` no forma parte de los resultados del proyecto ni de la base de datos.

La carpeta anterior, `datos\demo-asesor`, es la de la demostración con el XGBoost de DEV16. Queda como estaba y **no se usa**.

## 8. Ensayo y cuidados

**Ensayo:** haz los pasos 1 a 6 una vez antes de la reunión. Cada consulta crea una carpeta nueva, así que repetir no daña nada.

**Qué no hacer durante la demostración:**

- No quites `--workspace $demo` ni uses la carpeta `datos` directamente. Las consultas se publicarían entre los resultados del proyecto y quedarían pendientes de cargar en la base.
- No edites los archivos de `datos\demo-asesor-dev26\derivados\`.
- No abras ni muestres los videos de campo: tienen personas y placas (Ley N.° 29733).

## 9. Si algo falla

| Lo que ves | Qué pasa | Qué hacer |
|---|---|---|
| `No se encuentra la ruta de acceso` al pegar el bloque de la sección 3 | La carpeta del proyecto no está en esa ruta | Revisa que el disco D: esté conectado |
| `El término '.venv\Scripts\python.exe' no se reconoce` | No estás en la carpeta del proyecto | Vuelve a pegar el bloque de la sección 3 |
| `El término 'Pedir-Plan' no se reconoce` | PowerShell se cerró y olvidó los nombres cortos | Vuelve a pegar el bloque de la sección 3 |
| `Modelo activo: ninguno` o la consulta dice `model-median` | Falta la activación en la carpeta de la demostración | Ejecuta la sección 10 |
| `RUN_EXISTS: ya hay una consulta publicada con request_id` | Se usó el comando largo con un nombre ya usado | Usa `Pedir-Plan`, que pone un nombre nuevo cada vez |
| `INPUT_SCHEMA` y `la carpeta no existe` | Falta la carpeta de la demostración o algo dentro de ella | Ejecuta la sección 10 |
| `INPUT_SCHEMA` al usar tu propia solicitud (paso 7) | El archivo quedó con una coma o una comilla de menos | Vuelve a copiarlo desde `1-dia-tipico.json` y cambia solo los números |
| `invalid_input` | La solicitud dice otro caso u otra versión, o le faltan movimientos | Usa una de las 5 solicitudes de ejemplo |
| `Error PATH_NOT_ALLOWED` al abrir el informe | El informe no encontró la consulta | Ejecuta primero `Pedir-Plan` y después `Ver-Informe` |
| Las letras salen raras (`diagn�stico`) | Falta la línea `$env:PYTHONIOENCODING` | Vuelve a pegar el bloque de la sección 3 |
| El panel no abre (paso 8) | No hay ningún panel publicado | Sáltalo; avisa al equipo técnico |

## 10. Volver a armar la carpeta de la demostración (solo si se perdió)

Copia el modelo activo, la mediana y el plan actual, activa el modelo y toma las solicitudes de la prueba final. **No borra ni cambia nada del proyecto.** Si `datos\demo-asesor-dev26` ya existe, no lo ejecutes: avisa al equipo técnico.

```powershell
cd "D:\UPC\2026_01\Proyecto_de_investigacion_1\desarrollo\estimador-tiempos-semaforicos"
$env:PYTHONIOENCODING = "utf-8"
$py = ".venv\Scripts\python.exe"
$demo = "datos\demo-asesor-dev26"
$paquetes = "datos\derivados\paquetes\caso-001"
New-Item -ItemType Directory "$demo\derivados\paquetes\caso-001", "$demo\derivados\programas\caso-001", "$demo\solicitudes" | Out-Null
Copy-Item -Recurse "$paquetes\20261129T182158Z_20b1473b", "$paquetes\20261129T030800Z_8d2f2caa" "$demo\derivados\paquetes\caso-001\"
Copy-Item -Recurse "datos\derivados\programas\caso-001\20261031T041338Z_63437585" "$demo\derivados\programas\caso-001\"
& $py -m semaforo model activate --bundle "$demo\derivados\paquetes\caso-001\20261129T182158Z_20b1473b" --case "datos\casos\caso-001\case.json" --workspace $demo | Out-Null
$ejemplos = @{ "1-dia-tipico" = "P1-N070-V01"; "2-punta-manana-saturada" = "P2-N090-V01"; "3-frutales-cargado" = "P4-N100-V01"; "4-frutales-tranquilo" = "P4-N035-V01" }
foreach ($nuevo in $ejemplos.Keys) {
    $origen = (Select-String -List -SimpleMatch -Pattern "`"DEV26-FINAL-$($ejemplos[$nuevo])-S01-model`"" -Path "datos\derivados\consultas\caso-001\*\solicitud.json").Path
    (Get-Content $origen -Raw) -replace '"request_id": "[^"]*"', "`"request_id`": `"DEMO-$nuevo`"" | Set-Content -Encoding utf8 "$demo\solicitudes\$nuevo.json"
}
(Get-Content "datos\evidencia\dev18-f4\solicitudes\DEV18-F4-fuera-de-dominio.json" -Raw) -replace '"request_id": "[^"]*"', '"request_id": "DEMO-5-demanda-imposible"' | Set-Content -Encoding utf8 "$demo\solicitudes\5-demanda-imposible.json"
Get-ChildItem "$demo\solicitudes" | Select-Object Name
```

Después, vuelve a la sección 3.

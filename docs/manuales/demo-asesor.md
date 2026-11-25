Escrito para: el Product Owner, que ejecutará la demostración a mano frente al asesor. Asume que el proyecto ya funciona en esta laptop. No hace falta saber programar: cada comando se copia y se pega tal cual.

# Manual: demostración del estimador al asesor

## 1. Qué se demuestra

**Mensaje en una frase:** «Le doy al modelo cuántos vehículos llegan por cada movimiento del cruce Javier Prado con Los Frutales y, en segundos, me devuelve un plan de semáforo completo: el ciclo y el verde de cada tramo, dentro de las reglas del cruce».

| | Qué es | Dónde se ve |
|---|---|---|
| **Insumo (lo que entra)** | Una **solicitud**: la demanda de 15 minutos, en vehículos por hora, para cada uno de los 23 movimientos del cruce (M01 a M23), con la proporción de autos, motos, buses y camiones de cada uno | Un archivo de texto, por ejemplo `datos\demo-asesor\solicitudes\1-trafico-de-hoy.json` |
| **Proceso** | El modelo entrenado (XGBoost) propone la duración de los 4 tramos variables (t1, t3, t5 y t7). Después, las reglas del caso la revisan: mínimos y máximos de cada tramo, ámbares y rojos fijos, ciclo entre 120 y 240 s y segundos enteros. **No se abre SUMO**: tarda menos de un segundo | La pantalla de PowerShell |
| **Resultado (lo que sale)** | Una **respuesta**: el estado (aceptada, corregida o rechazada), el ciclo, la duración de los 9 tramos y el verde de cada sentido. Además, un informe que se abre en el navegador | En pantalla, en `respuesta.json` y en el informe HTML |
| **¿Sirve el plan?** | Eso se mide aparte, simulando en SUMO. Ya se hizo en DEV20: los planes del modelo tienen **unos 23 a 28 segundos menos de demora por vehículo** que el plan actual | Informe de la comparación (paso 6) |

**Tiempo de la demostración:** unos 15 minutos.

## 2. Lo que hay que decirle al asesor con honestidad

Conviene decirlo al empezar, en vez de esperar a que pregunte:

1. **Los datos son sintéticos.** La demanda sale del supuesto del PO del 31 de octubre de 2026 y de sus variaciones. Los videos todavía no se procesan.
2. **SUMO todavía no está calibrado** con datos reales. Usa los valores iniciales de los autos (DEV23 espera los videos).
3. **El modelo de esta demostración es XGBoost, entrenado con los 40 escenarios de DEV16.** En DEV16, el modelo elegido fue la mediana, que propone **siempre el mismo plan**. Para la demostración se usa XGBoost porque **sí cambia el plan según la demanda**, y eso es lo que se quiere mostrar. Además, es el que tiene comparación en SUMO (DEV20, paso 6).
4. **Ya se armó un conjunto mucho más grande y se volvió a elegir el modelo, de forma provisional:**
   - **DEV24:** 112 escenarios, del 35 % al 100 % de la demanda, todos etiquetados; 109 tienen un «mejor plan» de referencia.
   - **DEV25:** con 68 de esos escenarios se volvió a entrenar, y con otros 21 se eligió. **Volvió a ganar la mediana** (paso 6).
   - Todo es provisional: ningún modelo quedó congelado ni activado, y la base de datos no cambió.
5. **Los 23 a 28 s/veh menos de demora son una comparación de desarrollo, no la prueba final.** La prueba final es DEV26, con escenarios que el modelo nunca vio.

## 3. Antes de la reunión (5 minutos)

1. Cierra SUMO y otros programas pesados. La demostración no necesita SUMO, pero así la laptop responde rápido.
2. Abre **PowerShell**: menú Inicio, escribe `PowerShell` y pulsa Enter.
3. **Copia y pega este bloque completo** y pulsa Enter. Prepara la carpeta y unos nombres cortos que usan los pasos siguientes:

```powershell
cd "D:\UPC\2026_01\Proyecto_de_investigacion_1\desarrollo\estimador-tiempos-semaforicos"
$env:PYTHONIOENCODING = "utf-8"
$py = ".venv\Scripts\python.exe"
$demo = "datos\demo-asesor"
$caso = "datos\casos\caso-001\case.json"
$vigente = "$demo\derivados\programas\caso-001\20261031T041338Z_63437585"
function Pedir-Plan($nombre) {
    $id = "DEMO-$nombre-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    New-Item -ItemType Directory -Force "$demo\enviadas" | Out-Null
    $archivo = "$demo\enviadas\$id.json"
    (Get-Content "$demo\solicitudes\$nombre.json" -Raw) -replace '"request_id": "[^"]*"', "`"request_id`": `"$id`"" | Set-Content -Encoding utf8 $archivo
    & $py -m semaforo plan estimate --request $archivo --case $caso --model xgboost --current-program $vigente --workspace $demo
}
function Ver-Informe {
    $consulta = (Get-ChildItem "$demo\derivados\consultas\caso-001" | Sort-Object Name | Select-Object -Last 1).FullName
    & $py -m semaforo report query --query $consulta --case $caso --workspace $demo
    $informe = (Get-ChildItem "$demo\reportes\informes\consulta\caso-001" | Sort-Object Name | Select-Object -Last 1).FullName
    Start-Process "$informe\index.html"
}
Get-ChildItem "$demo\solicitudes" | Select-Object Name
```

**Qué hacen `Pedir-Plan` y `Ver-Informe`:**

- **`Pedir-Plan`** le pone a la solicitud un nombre nuevo con la fecha y la hora, porque la herramienta no acepta dos consultas con el mismo nombre. Después ejecuta el comando real, `semaforo plan estimate`, con el modelo XGBoost y el plan actual.
- **`Ver-Informe`** arma el informe de la última consulta y lo abre en el navegador.

Si el asesor quiere ver el comando real, está dentro del bloque, en la línea que empieza con `& $py`.

**Debe aparecer** la lista de 4 solicitudes:

```
1-trafico-de-hoy.json
2-punta-manana.json
3-frutales-cargado.json
4-demanda-imposible.json
```

Si no aparece o sale un error en rojo, ve a la sección 9.

> **Importante:** si cierras PowerShell, al abrirlo de nuevo hay que volver a pegar este bloque.

**Por qué una carpeta aparte (`datos\demo-asesor`):** tiene una copia del modelo y del plan actual. Las consultas de la demostración se guardan ahí y no se mezclan con los datos del proyecto ni con la base de datos.

## 4. Paso a paso de la demostración

### Paso 1. Mostrar el insumo

```powershell
notepad "$demo\solicitudes\1-trafico-de-hoy.json"
```

**Qué explicar mientras está abierto:**

- `case_id` y `case_version`: para qué cruce y qué versión de su descripción es la solicitud. Si no coinciden con el caso, se rechaza.
- `observation_start` y `observation_end`: el periodo de 15 minutos al que corresponde la demanda.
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

### Paso 2. Pedirle al modelo el plan

```powershell
Pedir-Plan "1-trafico-de-hoy"
```

Aparece un bloque largo de texto, la respuesta completa. **Lo importante son las 3 últimas líneas:**

```
Consulta DEMO-1-trafico-de-hoy-<fecha>-<hora>: corrected (modelo bundle-xgboost-78c65dfc4102fe1f)
Ciclo 229 s; verdes: jp_este_oeste 100 s, jp_oeste_este_recto 149 s, jp_oeste_este_flecha 44 s, frutales_sur 50 s, frutales_norte 66 s
Carpeta: ...\datos\demo-asesor\derivados\consultas\caso-001\<fecha>_<código>
```

**Qué explicar:**

- **`corrected` (corregida):** el modelo propuso, por ejemplo, 99,71 s para t1. Las reglas lo llevaron a segundos enteros (100 s) y revisaron que todo esté dentro de los límites. Si la propuesta ya cumpliera todo, diría `accepted` (aceptada).
- **El ciclo:** 229 s, la vuelta completa del semáforo.
- **Los verdes de cada sentido:** Javier Prado de este a oeste (100 s), Javier Prado de oeste a este recto (149 s) y con flecha de giro (44 s), y Los Frutales (50 y 66 s).
- **`duration_ms` → `total`**, en el bloque largo: cuántos milésimos de segundo tardó. Unos 5 a 12 ms.
- **El plan actual del cruce, para comparar:** ciclo 206 s, con t1 = 82, t3 = 45, t5 = 45 y t7 = 10.

### Paso 3. Abrir el informe de la consulta en el navegador

```powershell
Ver-Informe
```

Se abre una página escrita para alguien que conoce el cruce pero no la herramienta. Recórrela de arriba abajo:

1. **Título y estado.** El título dice el cruce. «Corregida» significa que las reglas ajustaron lo que propuso el modelo; en esta solicitud, solo lo redondearon a segundos enteros.
2. **Por qué.** Explica en una frase el ajuste: el modelo propuso, por ejemplo, 99,7 s y el semáforo trabaja en segundos enteros.
3. **En resumen.** El ciclo y el verde de cada sentido, al lado de lo que da hoy el plan actual. Es lo primero que conviene leer en voz alta.
4. **Tiempos sugeridos.** Esta es la tabla con **los tiempos que sugiere el modelo**, tramo por tramo. Para cada tramo dice:
   - qué pasa (quién tiene verde, quién ámbar, o si todo está en rojo);
   - en qué segundos del ciclo va;
   - cuánto dura en el plan sugerido y cuánto en el plan actual;
   - qué propuso el modelo. Los tramos de ámbar y de todo rojo dicen «no lo propone: fijo del cruce»;
   - qué ajustaron las reglas.
5. **Verde, ámbar y rojo de cada sentido.** Una tabla con los tres tiempos de cada sentido, que suman el ciclo, y una franja de colores. La franja muestra la luz de cada sentido en cada tramo, de izquierda a derecha.
6. **Demanda pedida.** Primero, el total por entrada del cruce. Después, el detalle por movimiento, con autos, motos, buses y camiones en porcentaje.
7. **Tiempo de cálculo.** Cuánto tardó la computadora: unas 12 milésimas de segundo. No es dinero.
8. **Modelo usado.** El nombre del modelo y la carpeta donde está guardado.
9. **Datos técnicos.** Van plegados: solo sirven para comprobar que la consulta no cambió.
10. **Palabras de esta página.** Qué significan ciclo, tramo, ámbar, todo rojo y las demás.

La misma página aclara que una consulta **no dice cuánto esperarán los vehículos**, porque no se simula. Eso se ve en el paso 6.

### Paso 4. Cambiar la demanda y ver que el plan cambia

Repite los pasos 2 y 3 con las otras dos solicitudes:

```powershell
Pedir-Plan "2-punta-manana"
```

```powershell
Pedir-Plan "3-frutales-cargado"
```

Después de cada uno puedes escribir `Ver-Informe` para abrir su informe.

**Lo que debe salir.** Esta tabla se puede mostrar directamente:

| Solicitud | Javier Prado E→O (veh/h) | Javier Prado O→E | Los Frutales N→S | Los Frutales S→N | Total | **Ciclo** | t1 | t3 (flecha) | t5 | t7 |
|---|---|---|---|---|---|---|---|---|---|---|
| Plan actual del cruce | — | — | — | — | — | **206 s** | 82 | 45 | 45 | 10 |
| 1. Tráfico de hoy | 1 974 | 2 007 | 408 | 162 | 4 550 | **229 s** | 100 | 44 | 50 | 11 |
| 2. Punta de la mañana | 1 991 | 1 289 | 323 | 128 | 3 731 | **211 s** | 99 | 28 | 49 | 11 |
| 3. Los Frutales cargado | 1 587 | 1 640 | 542 | 214 | 3 983 | **173 s** | 67 | 30 | 40 | 12 |

**Qué explicar:**

- En la punta de la mañana baja Javier Prado de oeste a este (1 289 frente a 2 007). El modelo **acorta la flecha (t3) de 44 a 28 s** y el ciclo baja a 211 s.
- Con menos vehículos en total, el ciclo es más corto. Con Los Frutales cargado, el ciclo baja a 173 s.
- **Una limitación que conviene decir antes de que la vea el asesor:** con Los Frutales cargado, el verde de Los Frutales (t5) **no sube** (40 s). Lo que hace el modelo es acortar todo el ciclo, y la parte de Los Frutales queda casi igual (23 % frente a 22 %). Aprendió con pocos ejemplos, de solo 40 escenarios. Con los 112 de DEV24 se volvió a entrenar (DEV25), pero XGBoost tampoco logró superar a la mediana. Lo explica el paso 6.

### Paso 5. Mostrar que no responde cualquier cosa

```powershell
Pedir-Plan "4-demanda-imposible"
```

Esta solicitud pide **9 999 veh/h en M01**, más de lo que cabe en el cruce. Debe salir:

```
Consulta DEMO-4-demanda-imposible-<fecha>-<hora>: out_of_domain (...)
- OUT_OF_DOMAIN: el flujo 9999.0 veh/h de «M01» queda fuera de los límites del caso: de 0.0 a 3600.0 veh/h
```

**Qué explicar:** si la demanda está fuera de lo que el cruce admite, la herramienta **no inventa un plan**. Dice por qué la rechaza, y la consulta igual queda registrada.

### Paso 6. Mostrar si los planes del modelo son mejores (sin correr nada)

Esto se simuló en SUMO en DEV20. Solo se abre el informe que ya existe:

```powershell
Start-Process "datos\reportes\comparaciones\caso-001\20261120T142927Z_f8262afd\informe.html"
```

**Qué explicar:**

- **Se compararon 5 alternativas** en 9 escenarios, con 13 semillas cada uno: 468 simulaciones en SUMO, sin ningún fallo.
  - el estimador elegido en DEV16 (la mediana);
  - XGBoost;
  - el plan actual del cruce;
  - Webster;
  - la mejor búsqueda en SUMO.
- **Demora frente al plan actual**, en promedio por vehículo:

| Alternativa | Diferencia con el plan actual | Intervalo del 95 % |
|---|---|---|
| Estimador elegido (mediana) | **−22,8 s/veh** | −43,7 a −4,7 |
| XGBoost (el de esta demostración) | **−28,4 s/veh** | −56,0 a −6,7 |
| Mejor búsqueda en SUMO | **−29,2 s/veh** | −58,9 a −6,3 |

- Los tres intervalos quedan enteros por debajo de cero: **los tres tienen menos demora que el plan actual**. XGBoost queda muy cerca de la mejor búsqueda, y entre esos tres no se puede decir cuál es mejor.
- **La diferencia está en el tiempo:**
  - la búsqueda en SUMO de un solo escenario tarda de 3 a 13 minutos y 162 simulaciones;
  - el modelo da su plan en milésimas de segundo.
- **Webster** no aplica: en todos los escenarios da un ciclo menor que los 120 s que admite el cruce.
- **Recordar el punto 5 de la sección 2:** es una comparación de desarrollo. La respuesta de la tesis sale de DEV26.

**Lo más reciente: DEV25, con el conjunto grande (provisional).** No tiene informe en el navegador; se cuenta con esta tabla. Se entrenó de nuevo con 68 escenarios y se simularon en SUMO 21 escenarios de validación, con 13 semillas cada uno: 819 simulaciones, sin ningún fallo.

| Plan | Demora promedio por vehículo |
|---|---|
| **Mediana (elegida otra vez)** | **59,9 s** |
| XGBoost entrenado con los 112 escenarios | 70,0 s |
| Plan actual del cruce | 88,1 s |

**Qué explicar:**

- **Los dos modelos vuelven a superar al plan actual.** Con la mediana, cada vehículo espera unos 28 s menos (intervalo del 95 %: de 10 a 47 s menos).
- **XGBoost se adapta a la demanda:** le gana a la mediana en 11 de 21 escenarios, casi todos con tráfico bajo o medio. Pero con Javier Prado muy cargado se equivoca mucho, y por eso pierde en el promedio.
- **Esa ventaja de la mediana no es segura:** con estos datos, el margen de duda incluye que XGBoost sea igual o mejor.
- **Hallazgo:** en muchos escenarios, varios planes distintos quedan casi empatados en SUMO. El «mejor plan» que se usa para enseñar cambia por detalles al azar, y eso pone un techo a lo que cualquier modelo puede aprender. Es el siguiente punto por resolver.
- **Por qué la demostración sigue con el XGBoost de DEV16:** es el que tiene la comparación completa en SUMO de DEV20, con 5 alternativas. Los modelos de DEV25 todavía son borradores.
- El detalle está en `docs\actas\2026-11-24-dev25-f0-plan-provisional.md`.

### Paso 7 (opcional). Que el asesor proponga su propia demanda

1. Haz una copia de una solicitud con otro nombre:

   ```powershell
   Copy-Item "$demo\solicitudes\1-trafico-de-hoy.json" "$demo\solicitudes\5-asesor.json"
   notepad "$demo\solicitudes\5-asesor.json"
   ```

2. En el Bloc de notas, cambia **solo** algunos `flow_vph`, por ejemplo baja M01 a M05 a la mitad. El nombre (`request_id`) no hace falta cambiarlo: `Pedir-Plan` le pone uno nuevo.

   No borres comas ni comillas. Guarda con Ctrl+G (o Ctrl+S) y cierra.
3. Ejecuta `Pedir-Plan "5-asesor"` y después `Ver-Informe`.

**Para que el plan tenga sentido**, cada movimiento debe quedar entre 0 y 3 600 veh/h, y el total no muy lejos de los ejemplos: entre unos 2 000 y 5 000 veh/h. Si la demanda es muy distinta de lo que el modelo vio al aprender, la respuesta trae el aviso `FUERA_DE_LO_APRENDIDO`. Igual propone un plan, pero avisa que es menos confiable.

## 5. Resumen para la diapositiva o la pizarra

```
INSUMO                         PROCESO (sin SUMO, < 1 s)                  RESULTADO
Demanda de 15 min:      →      1. Revisa la solicitud y el dominio   →    Estado: aceptada / corregida / rechazada
23 movimientos (veh/h)         2. El modelo propone t1, t3, t5, t7         Ciclo (s)
+ composición                  3. Las reglas del cruce corrigen:           Duración de los 9 tramos
  (auto, moto, bus,               mínimos y máximos, ámbares fijos,        Verde por sentido
   camión)                        ciclo de 120 a 240 s, enteros            Informe HTML y registro
```

Y aparte: **el beneficio se mide simulando en SUMO.** En desarrollo:

- **DEV20:** unos 23 a 28 s/veh menos que el plan actual.
- **DEV25:** unos 28 s/veh menos con la mediana, en 21 escenarios de validación.

## 6. Dónde quedan los archivos

| Qué | Dónde |
|---|---|
| Solicitudes de la demostración | `datos\demo-asesor\solicitudes\` |
| Copia de cada solicitud enviada, con su nombre nuevo | `datos\demo-asesor\enviadas\` |
| Cada consulta: `solicitud.json`, `respuesta.json` y `manifiesto.json` | `datos\demo-asesor\derivados\consultas\caso-001\<fecha>_<código>\` |
| Informes de las consultas | `datos\demo-asesor\reportes\informes\consulta\caso-001\<fecha>_<código>\index.html` |
| Informe de la comparación en SUMO (DEV20) | `datos\reportes\comparaciones\caso-001\20261120T142927Z_f8262afd\informe.html` |
| Resultado de DEV25 (provisional) | `docs\actas\2026-11-24-dev25-f0-plan-provisional.md` |

Todo eso está dentro de `datos\`, que **no se sube a GitHub**. La carpeta `demo-asesor` no forma parte de los resultados del proyecto ni de la base de datos.

## 7. Ensayo antes de la reunión

Haz los pasos 1 a 6 una vez el día anterior. Cada consulta crea una carpeta nueva, así que repetir la demostración no daña nada: solo agrega carpetas en `datos\demo-asesor`.

## 8. Qué no hacer durante la demostración

- No uses `--workspace datos` ni quites `--workspace $demo`. Las consultas se publicarían entre los datos del proyecto y quedarían pendientes de cargar en la base.
- No edites los archivos de `datos\demo-asesor\derivados\`.
- No copies a `datos\demo-asesor` los modelos nuevos de DEV25. `--model xgboost` usa el XGBoost más reciente de la carpeta, así que los planes dejarían de coincidir con las tablas de este manual.
- Desde DEV25, una consulta con `--workspace datos` y sin modelo activo usa la mediana nueva: ciclo de 186 s, el mismo para cualquier demanda. Es otra razón para usar siempre `--workspace $demo`.
- No abras ni muestres los videos de campo: tienen personas y placas (Ley N.° 29733).

## 9. Si algo falla

| Lo que ves | Qué pasa | Qué hacer |
|---|---|---|
| `No se encuentra la ruta de acceso` al pegar el bloque de la sección 3 | La carpeta del proyecto no está en esa ruta | Revisa que el disco D: esté conectado y que la ruta sea la del proyecto |
| `El término '.venv\Scripts\python.exe' no se reconoce` | No estás en la carpeta del proyecto | Vuelve a pegar el bloque de la sección 3 |
| `El término 'Pedir-Plan' no se reconoce` | PowerShell se cerró y olvidó los nombres cortos | Vuelve a pegar el bloque de la sección 3 |
| `RUN_EXISTS: ya hay una consulta publicada con request_id` | Se usó el comando largo con un nombre ya usado | Usa `Pedir-Plan`, que pone un nombre nuevo cada vez |
| `INPUT_SCHEMA` y `la carpeta no existe` | Falta la carpeta de la demostración o el plan actual dentro de ella | Ejecuta la sección 10 |
| `INPUT_SCHEMA` al usar tu propia solicitud (paso 7) | El archivo quedó con una coma o una comilla de menos | Vuelve a copiarlo desde `1-trafico-de-hoy.json` y cambia solo los números |
| `invalid_input` | La solicitud dice otro caso u otra versión, o le faltan movimientos | Usa una de las 4 solicitudes de ejemplo |
| `Error PATH_NOT_ALLOWED` en el paso 3 | El informe no encontró la consulta | Ejecuta primero `Pedir-Plan` y después `Ver-Informe` |
| El informe dice «genere el informe con --case» o muestra `jp_este_oeste` en vez del nombre de la calle | Se pegó una versión antigua del bloque de la sección 3, o falta `datos\casos\caso-001\nombres.json` | Vuelve a pegar el bloque de la sección 3; si sigue igual, avisa al equipo técnico |
| Las letras salen raras (`diagn�stico`) | Falta la línea `$env:PYTHONIOENCODING` | Vuelve a pegar el bloque de la sección 3 |

## 10. Volver a armar la carpeta de la demostración (solo si se perdió)

Copia los dos modelos de DEV16, el plan actual y las solicitudes de ejemplo de DEV18 F4. **No borra ni cambia nada del proyecto.** Si `datos\demo-asesor` ya existe, no lo ejecutes: avisa al equipo técnico.

```powershell
cd "D:\UPC\2026_01\Proyecto_de_investigacion_1\desarrollo\estimador-tiempos-semaforicos"
$demo = "datos\demo-asesor"
$sol = "datos\evidencia\dev18-f4\solicitudes"
New-Item -ItemType Directory "$demo\derivados\paquetes\caso-001", "$demo\derivados\programas\caso-001", "$demo\solicitudes" | Out-Null
Copy-Item -Recurse "datos\derivados\paquetes\caso-001\20261120T002505Z_6a96eed3", "datos\derivados\paquetes\caso-001\20261120T002508Z_c021b024" "$demo\derivados\paquetes\caso-001\"
Copy-Item -Recurse "datos\derivados\programas\caso-001\20261031T041338Z_63437585" "$demo\derivados\programas\caso-001\"
$ejemplos = @{ "1-trafico-de-hoy" = "DEV18-F4-P1-N085-V01-S01-xgboost"; "2-punta-manana" = "DEV18-F4-P2-N070-V01-S01-xgboost"; "3-frutales-cargado" = "DEV18-F4-P4-N075-V01-S01-xgboost"; "4-demanda-imposible" = "DEV18-F4-fuera-de-dominio" }
foreach ($nuevo in $ejemplos.Keys) { (Get-Content "$sol\$($ejemplos[$nuevo]).json" -Raw) -replace '"request_id": "[^"]*"', "`"request_id`": `"DEMO-$nuevo`"" | Set-Content -Encoding utf8 "$demo\solicitudes\$nuevo.json" }
```

Después, vuelve a la sección 3.

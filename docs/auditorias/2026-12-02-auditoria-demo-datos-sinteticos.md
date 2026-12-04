Escrito para: el Product Owner, que hará la demostración al asesor con datos sintéticos.

# Auditoría: ¿está listo el proyecto para la demostración con datos sintéticos?

**Fecha:** 2 de diciembre de 2026. **Versión revisada:** commit `37fb303`, etiqueta `v0.1.0`, sin cambios pendientes.

Esta auditoría solo revisó y probó. Las consultas de ensayo se hicieron en una carpeta aparte (`D:\tmp\auditoria-demo`), que se borró al terminar. No se tocó ningún archivo de `datos\` ni la base.

## 1. Conclusión

**El programa está listo; el material para presentarlo, no.**

- Todo lo técnico funciona y está comprobado: la instalación, el modelo activo, las consultas, los informes, la base de datos y las pruebas.
- Hay **tres cosas que corregir antes de la reunión**, todas de material y no de programa:
  - el manual de la demostración;
  - el panel de resultados;
  - la rama principal en GitHub.

  Si la demo se hace con el manual de hoy, se mostraría un modelo distinto del que ganó la prueba final y unos números que ya no son los vigentes.

## 2. Lo que está bien

| Revisión | Resultado |
|---|---|
| Diagnóstico del equipo (`doctor`) | Todo bien: Python 3.12.3, SUMO 1.27.1, 218 GiB libres, PostgreSQL encendido |
| Modelo activo | `bundle-xgboost-plan-86fa58fd9fc8687a`, el clasificador que ganó DEV26. Figura como «borrador»: el congelamiento está registrado como hito de la prueba (acta DEV30, sección 7) |
| Consulta con el modelo activo (4 solicitudes de ejemplo) | 3 aceptadas y 1 rechazada como corresponde (9 999 veh/h en M01). Responde en 3 a 16 milésimas de segundo |
| Informe de cada consulta | Se genera y se lee bien: estado, por qué, resumen frente al plan actual, tramos, franja de colores, demanda y aviso de que no se simula |
| Informe de la prueba final (DEV26) | Existe: `datos\reportes\comparaciones\caso-001\20261201T205703Z_9ad046a1\informe.html` |
| Base de datos (`bd verificar`) | Íntegra: 42 076 archivos revisados, 0 cambiaron. Coincide con las huellas guardadas en git |
| Pruebas | Validación completa cumplida dos veces seguidas (6 463 pruebas). La reconstrucción de la base pasó 20 de 20 veces |
| Instalación en otra carpeta | Probada desde cero en DEV29 |
| Respaldo y restauración | Probados en DEV30 |
| Código en GitHub | Rama `punto_de_retorno` y etiqueta `v0.1.0` subidas |

## 3. Hallazgos

### A1. El manual de la demostración está desactualizado (grave para la demo)

`docs\manuales\demo-asesor.md` se escribió para DEV25. Funciona tal como está, pero:

- **Muestra otro modelo:** usa el XGBoost de DEV16 (ciclo de 229 s para el «tráfico de hoy»). El que ganó la prueba final y está activo es el clasificador de DEV26, que para la misma solicitud da 193 s.
- **Cuenta resultados viejos:** dice que DEV26 todavía falta, que ganó la mediana y que el beneficio es de 23 a 28 s por vehículo (DEV20). El resultado vigente es el de DEV26: **17,5 s menos por vehículo que el plan actual** (intervalo del 95 %: de 6,3 a 36,0 s menos).
- **Prohíbe usar la carpeta `datos`,** que es justamente donde está el modelo activo.

**Qué hacer:** reescribir el manual con el modelo activo y el informe de DEV26 como paso 6, y volver a ensayarlo. Tiempo: unas 2 horas de mi trabajo.

### A2. El modelo casi siempre da el mismo plan (hay que contarlo bien)

Con las solicitudes de ejemplo:

| Solicitud | Ciclo |
|---|---|
| 1. Tráfico de hoy | 193 s |
| 2. Punta de la mañana | **193 s, el mismo plan** |
| 3. Los Frutales cargado | 172 s |
| 4. Demanda imposible | rechazada |

En la prueba final pasó lo mismo: **el modelo eligió el plan de 193 s en 18 de 22 escenarios.** Los otros planes (121 y 172 s) salieron casi siempre con el aviso «fuera de lo aprendido».

Esto no es una falla del programa. El modelo elige entre 41 planes ya probados, y para la mayoría de las demandas el mejor es el mismo (acta DEV26, I13). Pero el mensaje «cambia el plan según la demanda» no se sostiene con estas solicitudes.

**Qué hacer:** contar en la demo que la mejora viene sobre todo de dejar el plan actual, y elegir solicitudes que muestren los cambios reales, por ejemplo una de Los Frutales cargado y otra de tráfico alto. Va dentro del arreglo de A1.

### A3. El panel de resultados está desactualizado (medio)

El panel (`bd panel`) es la página pensada para el asesor o el jurado.

- Su texto de avance (`docs\panel\avance.toml`) no se tocó desde DEV21: muestra DEV22 a DEV30 como «pendiente», y su alcance dice «antes de entrenar el modelo».
- El último panel publicado es del 21 de noviembre, con otra base.
- La última evidencia de la base (`bd evidencia`) es del 10 de noviembre. Ese comando es lento con tantas corridas (pendiente de decidir).

**Qué hacer:** si se va a mostrar el panel, actualizar el avance y publicar uno nuevo; si no, no abrirlo en la reunión. Tiempo: 1 hora de mi trabajo, más lo que tarde `bd evidencia` si se quiere esa página al día.

### A4. La rama principal de GitHub está atrasada (medio)

- `main` en GitHub va 166 cambios detrás de `punto_de_retorno`, y su último cambio es del 8 de noviembre.
- Si el asesor abre el repositorio, verá `main` por defecto.

**Qué hacer:** pasar `punto_de_retorno` a `main`, solo con tu orden, porque cambia lo que se ve en GitHub. O darle al asesor el enlace de la rama o de la etiqueta `v0.1.0`.

### A5. Detalles menores

- **README:** su línea de estado sigue en DEV31 del 8 de noviembre. No explica los comandos de consulta, modelo y comparación (`plan`, `model`, `evaluate`); eso solo está en los manuales.
- **Informe de consulta:** dice «el modelo solo propone los tramos variables». Con el clasificador, el modelo elige un plan entero de una lista. No es falso, pero conviene saberlo si el asesor pregunta.
- **Respaldo de DEV30:** se tomó antes de activar el modelo. Restaurarlo deja el proyecto sin modelo activo; se reactiva con un comando.
- **Consulta de prueba en `datos`:** la consulta `DEV30-activacion-prueba-1` está publicada pero no cargada en la base. No afecta la demo; se cargaría con la próxima `bd cargar`.
- **Material de presentación:** el guion de `docs\presentaciones` es del 3 de noviembre y la presentación de `documentacion\presentacion` es del 10 de noviembre. Ninguno tiene el resultado de DEV26.

## 4. Lo que hay que decirle al asesor con honestidad

1. **Datos sintéticos:** la demanda es supuesta; los videos no se procesaron.
2. **SUMO sin calibrar:** los números valen para el cruce simulado, no para el real.
3. **Resultado principal:** 17,5 s menos de demora por vehículo que el plan actual, en 22 escenarios que el modelo nunca vio.
4. **Metas no cumplidas:** I12 (6,9 % detrás del mejor plan) e I13 (ciclo con 11,3 s de diferencia). I15 solo se pudo medir frente al plan actual, porque Webster no aplica en este cruce.
5. **El modelo y la mediana empatan** salvo en tráfico alto. La ganancia viene de cambiar el plan actual.
6. **Rapidez:** el modelo responde unas 4 900 veces más rápido que buscar el plan en el simulador.

## 5. Orden sugerido

| Paso | Quién | Tiempo |
|---|---|---|
| 1. Reescribir y ensayar el manual de la demo (A1 y A2) | Claude | ~2 h |
| 2. Actualizar el panel o decidir no mostrarlo (A3) | PO decide; Claude hace | ~1 h |
| 3. Pasar la rama a `main` o compartir el enlace de `v0.1.0` (A4) | PO decide | minutos |
| 4. Ensayo completo de la demo, una vez antes de la reunión | PO | ~30 min |

## 6. Seguimiento (2026-12-03)

El PO pidió rehacer el manual y actualizar el panel. A4 (rama `main`) quedó sin decidir.

- **A1 y A2, hechos.**
  - El manual nuevo usa la carpeta `datos\demo-asesor-dev26`, con el modelo de DEV26 activado con `model activate`.
  - Las solicitudes son 4 escenarios de la prueba final, más la imposible. Así, cada plan pedido en vivo tiene su resultado simulado: el modelo iguala al mejor plan del simulador en los cuatro.
  - Cuenta con honestidad que el plan se repite y cuándo cambia.
  - Sus comandos se ejecutaron tal como están escritos, también los de rearmar la carpeta desde cero, que dio las mismas solicitudes y los mismos planes.
- **A3, hecho con un límite.**
  - Avance al día: DEV22 a DEV25 en curso, y DEV26 a DEV30 hechas.
  - Nota del protocolo corregida: la base guarda `CASO001_DEV24_M1`, con la regla C.
  - Dos textos fijos del programa del panel decían que la prueba final «todavía no se hace»; ahora dependen de los datos. La página «Evaluación final» muestra el total en palabras comunes, el error de los tiempos aparte y el desglose por acceso plegado. Commit `9a93ac4`, con una prueba nueva.
  - **Límite:** la página «Evidencia» sigue diciendo que la comprobación es de otra versión. `bd evidencia` no escala con 20 939 corridas (acta de cierre de DEV21, sección 5) y no se corrió.
- **Hallazgo nuevo:** el archivo de datos del panel pesa unos 328 MB, contra 100 MB el 21 de noviembre. Chrome lo abre en unos 5 segundos, así que no impide usarlo.

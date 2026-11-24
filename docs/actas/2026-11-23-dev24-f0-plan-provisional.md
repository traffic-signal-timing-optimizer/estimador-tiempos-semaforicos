Escrito para: el Product Owner, que autorizó escribir el plan de DEV24 y ejecutarlo sin esperar su visto bueno, y que lo revisará al despertar.

# Acta 2026-11-23: DEV24 · F0 (plan del conjunto principal provisional) y primer tramo

- **Orden del PO (2026-11-23, 01:50 aprox.):** «Podemos hacer que escribes el plan y ejecutas automáticamente sin esperar mi ok». Debe avanzar «hasta las 10 am».
- **Qué significa:** este plan **no tuvo el visto bueno previo del PO**. Por eso todas las decisiones son prudentes y reversibles:
  - nada se borra;
  - no se toca la base de datos;
  - no se congela el protocolo del experimento principal;
  - todo queda rotulado **provisional**.

  Si el PO cambia una decisión, se rehace lo afectado.
- **Rama:** `punto_de_retorno`. Sin push.
- **Código:** commit `9bb8241`, con `scripts/dev24_especificacion.py`, `scripts/dev24_particion.py` y `scripts/dev24_etiquetar.py`.

## 1. Para qué sirve

DEV24 construye el conjunto principal de escenarios con su etiqueta, que es el mejor plan encontrado en SUMO. Con él, DEV25 entrena y elige el estimador del caso.

La tarea depende de DEV23 (calibración), que espera los videos. Este conjunto se hace **ya, con los valores actuales de los autos**, para tener **el modelo funcionando con datos sintéticos**, que es la meta del PO. Cuando haya calibración real, se vuelven a correr las simulaciones con los valores calibrados. El código y el procedimiento no se rehacen.

## 2. Decisiones (tomadas por delegación del PO, todas revisables)

| # | Decisión | Por qué |
|---|---|---|
| D1 | **56 familias de 2 variantes, es decir 112 escenarios.** Las dos variantes de una familia son dos sorteos de demanda dentro de ±5 % del mismo centro y van siempre a la misma parte | Casi el triple de los 40 de DEV16. Las variantes dan más ejemplos sin fuga: un parecido nunca queda uno en entrenamiento y otro en prueba |
| D2 | **Los 4 patrones de DEV16** (P1 como ESC-SINT-001, P2 punta de la mañana, P3 punta de la tarde, P4 Los Frutales reforzado) **por 14 niveles, del 35 % al 100 %** de la demanda de ESC-SINT-001, de 5 en 5 | DEV16 iba del 55 % al 100 %. El ensayo de calibración sin saturar mostró que las horas medias existen y se miden mejor: el modelo debe saber qué hacer con ellas |
| D3 | **Un conjunto nuevo, con semilla maestra 24.** No reutiliza el de DEV16 | El conjunto de DEV16 ya sirvió para elegir el modelo. El principal debe ser independiente |
| D4 | **Partición 0,6 / 0,2 / 0,2 por familia (34 / 11 / 11).** Se prueban las semillas 1, 2, 3… y se publica la primera cuya validación y cuya prueba tengan los 4 patrones, un nivel de 90 % o más y otro de 50 % o menos. Salió la semilla 1 | La misma regla de DEV16, más exigente. Las proporciones siguen siendo las provisionales de DEC07 |
| D5 | **Protocolo `CASO001_DEV24_PROVISIONAL`, con los mismos valores que el de DEV16:**<br>- B = 40 planes sorteados, más el plan actual;<br>- 3 semillas de búsqueda;<br>- 3 finalistas con 13 semillas;<br>- regla `selection-1.2.0`;<br>- epsilon de 2 s.<br>**No es el protocolo congelado del experimento principal** | Congelar el protocolo (DEC07) es una decisión del investigador y el asesor, con la calibración real. La regla 1.2.0 está bloqueada en un protocolo `main_experiment` (DEV16, C2), así que no se puede usar por error |
| D6 | **Menú común propio** (`DEV24-PROVISIONAL`): los 112 escenarios sortean los mismos planes | Lo aprendido en DEV16 (H1): sin menú común, el modelo aprende la suerte del sorteo |
| D7 | **Orden: entrenamiento, después validación y al final prueba.** Dentro de cada parte, un orden fijo que mezcla patrones y niveles | Un avance parcial ya sirve para entrenar con demandas variadas. La prueba se etiqueta pero no se mira hasta DEV26 |
| D8 | **Por tramos:**<br>- desde 5 minutos antes de la hora pedida no empiezan corridas nuevas;<br>- a la hora pedida se cancela lo que siga en marcha;<br>- lo cancelado se repite al seguir;<br>- para continuar se lanza el mismo comando | La búsqueda ya anota cada corrida en su bitácora (DEV14). No hace falta correr todo de una vez |
| D9 | **Recursos:**<br>- 4 simulaciones a la vez como máximo;<br>- ninguna corrida nueva con menos de 2 GB de memoria libre;<br>- se detiene con menos de 50 GB de disco;<br>- prioridad baja, para no trabar la computadora | Las reglas de DEV16. Al lanzar había 3,9 GB de memoria libre, 351 GB de disco y ningún SUMO abierto |
| D10 | **La base de datos no se toca en este tramo.** La carga y la conciliación se harán al terminar los 112, en una sola reconstrucción | Una carga sin supervisión, de noche, es un riesgo innecesario |

## 3. Costo estimado

- **Por escenario:** 162 simulaciones, igual que en DEV16.
- **En total:** 112 × 162 = 18 144 simulaciones.
- **Tiempo:** en DEV16, 40 escenarios tomaron unas 6 horas con 4 a la vez. Los de demanda alta tardan más (hasta 80 min uno solo) y los de demanda baja, menos. Para los 112 se calculan **de 14 a 18 horas** de computadora, es decir, **unos 2 o 3 tramos** como el de esta noche.
- **Disco:** unos 40 GB.

## 4. Lo que falta después de los 112

1. Carga en la base y conciliación (D10).
2. Inspección contra la documentación y acta de cierre de DEV24.
3. DEV25: entrenar la mediana y XGBoost con este conjunto y elegir el estimador.
4. Cuando lleguen los videos, la calibración real (DEV23 F4). Después se repiten las simulaciones de DEV24 con los tipos calibrados.

## 5. Primer tramo (esta noche)

- **Lanzado:** a las 02:02, con detención a las 10:00.
- **Conjunto:** `datos/derivados/escenarios/caso-001/20261123T070153Z_da718bd4` (112 escenarios, 134 439 vehículos).
- **Partición:** `datos/derivados/particiones/caso-001/da718bd47f338f99`. Registro de las semillas probadas: `datos/evidencia/dev24-provisional/particion.json`.
- **Protocolo:** `datos/derivados/protocolos/caso-001/dev24-provisional.json`.
- **Especificación:** `docs/dev24/especificacion-principal-provisional.json`.
- **Bitácoras y registro del tramo:** `datos/evidencia/dev24-provisional/`.
- **Resultado del tramo:** se agrega al terminar (sección 6).

## 6. Resultado del primer tramo (02:02 a 10:00)

- **Etiquetados:** 55 de 112 escenarios, todos de entrenamiento. Los 55 tienen plan de referencia y ninguno tuvo problemas de evidencia.
- **Cortado por la hora:** `P2-N080-V02-S01`. Sus corridas sin terminar no quedaron anotadas y se repiten en el próximo tramo.
- **Tiempo por escenario:** de 2,8 min (35 %) a 13,0 min (100 %), con 4 a la vez. El ritmo coincide con la estimación de la sección 3.
- **Al terminar:** ningún SUMO quedó abierto, había 4,6 GB de memoria libre y 359 GB de disco. La base de datos no se tocó.
- **Falta:** 57 escenarios: 13 de entrenamiento, 22 de validación y 22 de prueba. Al mismo ritmo, son **unas 8 o 9 horas**, es decir, un tramo más como el de esta noche.
- **Cómo seguir:** el mismo comando de la sección 5, con otra hora en `--hasta`. Los escenarios con `resumen.json` se saltan.
- **Registro:** `datos/evidencia/dev24-provisional/tramo-01.log`.
- El próximo tramo se lanza cuando el PO lo indique.

## 7. Segundo tramo: los 112 terminados

- **Orden del PO (2026-11-23):** «lanza el siguiente tramo restante». Se lanzó a las 15:50, sin hora de corte, y terminó a las 00:59 del 2026-11-24. Registro: `datos/evidencia/dev24-provisional/tramo-02.log`.
- **El código ya incluía el commit `a7ad56e`**, con el manual de la demostración. Los guiones de DEV24 no cambiaron y no había cambios sin guardar.
- **Resultado:** 112 de 112 escenarios etiquetados. **109 tienen plan de referencia** y ninguno tuvo problemas de evidencia.

| Parte | Escenarios | Con referencia | Sin referencia |
|---|---|---|---|
| Entrenamiento | 68 | 68 | 0 |
| Validación | 22 | 21 | 1: `P1-N085-V02-S01` |
| Prueba | 22 | 20 | 2: `P3-N100-V02-S01` y `P3-N095-V01-S01` |

- **Por qué 3 quedaron sin referencia:** el motivo es `no_eligible_finalist`.
  - En los tres escenarios, ninguno de los 3 finalistas cumplió la regla `selection-1.2.0` al repetirlo con 13 semillas, porque tuvo más de 3 colapsos.
  - Los tres son de demanda alta (85 % a 100 %). Ahí el escenario de SUMO es sensible a la semilla, como ya se vio en DEV16 y DEV20.
  - No es un error. La regla dice no poner etiqueta antes que poner una dudosa. Esos 3 escenarios no sirven para entrenar ni para medir el modelo contra una referencia.
- **Al terminar:** ningún SUMO quedó abierto, había 4,2 GB de memoria libre y 316 GB de disco. La base de datos no se tocó.
- **Siguiente (espera el OK del PO):**
  1. carga en la base y conciliación, en una sola reconstrucción (D10);
  2. inspección y acta de cierre de DEV24;
  3. DEV25.

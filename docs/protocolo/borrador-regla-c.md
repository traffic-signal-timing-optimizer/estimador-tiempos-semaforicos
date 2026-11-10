Escrito para: el Product Owner, para usar el borrador y explicárselo al asesor.

# Borrador de protocolo con la regla C (DEC06)

- **Fecha:** 2026-11-09.
- **Archivo:** `docs/protocolo/borrador-dev16-regla-c.json` (identificador `CASO001_DEV16_BORRADOR_REGLA_C`).
- **Estado:** borrador. **No está congelado** y no debe congelarse todavía (sección 4).
- **Relacionado:** `docs/actas/2026-11-09-dec06-regla-c.md` (la decisión y su programación).

## 1. Qué es el protocolo, en palabras simples

Es el **reglamento del experimento**: un archivo que fija cómo se mide una simulación, qué semillas se usan en cada etapa y cuándo una simulación cuenta o no cuenta. Se escribe antes de generar los resultados que importan, para que nadie pueda decir que las reglas se ajustaron después de ver los números.

Tiene dos estados:
- **Borrador:** se puede cambiar. Sirve para desarrollar con datos sintéticos (es lo que usan DEV14 y DEV16).
- **Congelado:** queda registrado con fecha y ya no se cambia. Es el que vale para el experimento principal (DEV24).

## 2. Qué cambia en este borrador

Es una copia del protocolo del piloto de DEV14. Solo cambia lo siguiente:

| Campo | Piloto (estricto) | Este borrador (regla C) | Qué significa |
|---|---|---|---|
| `protocol_id` | `CASO001_DEV14_PILOTO` | `CASO001_DEV16_BORRADOR_REGLA_C` | Otro nombre para no confundirlos |
| `censoring_policy` | `complete_cohort_or_no_label` | `approved_alternative` | Antes: una simulación con vehículos sin terminar no daba etiqueta. Ahora: sí cuenta, con una regla aprobada |
| `alternate_censoring_rule` | vacío | `selection-1.1.0` | El identificador de la regla C |
| `approval_reference` | vacío | DEC06 y el acta del 2026-11-09 | Dónde consta que el PO aprobó la regla |
| `metric_definition` | «demora en cohorte completa» | Añade que, con la cohorte incompleta, la demora y las detenciones son la **cota inferior** | Texto que describe lo que el programa hace |

Todo lo demás es igual al piloto: presupuesto de búsqueda (20), 3 finalistas, semillas 1001–1003 (búsqueda), 2001–2013 (finalistas) y 3001–3013 (finales, sin usar), empate de 2 s, la zona de medición y los umbrales de cola y detención.

**La regla C completa** (qué es limpia, aislada y colapso; cuántos colapsos se toleran) está en el programa y en el acta de DEC06. El protocolo solo la **nombra** con su identificador; si el identificador no es el de una regla programada, el programa rechaza el protocolo.

## 3. Cómo usarlo ahora

- **Para desarrollar (DEV16, datos sintéticos):** este borrador basta. El programa acepta un protocolo borrador que declare la regla C y no exige que sea el del experimento principal.
- **Para usarlo en una búsqueda:** copiarlo a `datos/derivados/protocolos/caso-001/` y cargarlo con `python -m semaforo bd cargar`. La búsqueda se arma con la regla C (`RULE_C_POLICY`).
- **Protección contra descuidos:** si un protocolo es del experimento principal (`main_experiment`), el programa exige que declare la misma regla que usa la búsqueda. Si no coinciden, rechaza la búsqueda antes de simular.
- **No hace falta publicarlo hoy.** Se publica cuando empiece DEV16.

## 4. Por qué no se congela todavía

Congelar exige que el protocolo del experimento principal tenga **todos** sus criterios resueltos. Hoy faltan:

| Falta | Decisión | Quién |
|---|---|---|
| Margen de aceptación, error de conteo y ajuste de la simulación (hoy vacíos) | DEC05 y DEC07 | Investigador y asesor |
| Zona de medición (la red mide 471 m de Javier Prado y se midieron 800 m) | DEC04 | Especialista y desarrollador |
| Criterios de calibración (volumen y cola o tiempo de recorrido) | DEC05 | Investigador, con los aforos de los videos |
| Parámetros de Webster | DEC08 | Especialista de tránsito |
| Confirmar los valores D1 y D2 de la regla C (acta de DEC06) | DEC06 | PO |
| Referencia de aprobación del protocolo | DEC06 | Investigador y asesor |

El programa lo impide a propósito: un protocolo principal congelado con criterios vacíos se rechaza.

**Congelarlo antes de tiempo sería peor que esperar:** quedaría registrado con valores provisionales y habría que justificar después por qué se cambió.

## 5. Cómo explicárselo al asesor

En cinco frases:

1. «Al buscar el mejor plan para un escenario, algunas simulaciones tienen incidentes: SUMO retira un vehículo atascado o hay un choque.»
2. «Descartar todo plan que tenga un solo incidente dejó el piloto sin ninguna referencia, porque la demanda supuesta satura el cruce.»
3. «Definimos tres clases: limpia, incidente aislado (a lo sumo un teletransporte, un choque y el 1 % de vehículos sin terminar) y colapso. Todas cuentan con su demora; un plan tolera un solo colapso en 13 simulaciones.»
4. «Cuando quedan vehículos sin terminar no promediamos solo a los que terminaron, porque eso esconde a los más demorados: usamos una cota inferior que los incluye.»
5. «Con esta regla el piloto sí produce una referencia. Es un ejemplo con demanda supuesta; la regla se fijó después de ver el piloto, así que lo presentamos como exploratorio y la congelaremos antes del experimento principal.»

**Qué pedirle al asesor:**
- ¿Está de acuerdo con tolerar un colapso en 13 simulaciones y ninguno en las 3 de la búsqueda?
- ¿Está de acuerdo con el umbral del 1 % de vehículos sin terminar? (con 0 % ganaría otro plan, así que conviene justificarlo.)
- ¿Prefiere otra forma de contar los vehículos que no terminan?

**Qué mostrarle:** la tabla de clases del acta de DEC06 (50 limpias, 11 aisladas, 41 colapsos en el piloto) y la tabla de los tres finalistas.

## 6. Cómo se congela cuando llegue el momento

1. Resolver lo de la sección 4 y anotar la decisión del asesor en un acta de `docs/actas/`.
2. Copiar este borrador con un nombre nuevo (por ejemplo `CASO001_PRINCIPAL_V1`), con `status` en `frozen` y `purpose` en `main_experiment`, completando los campos vacíos y la `approval_reference`.
3. Comprobar que el programa lo acepta: debe cumplir el contrato y declarar la regla de la búsqueda.
4. Publicarlo en `datos/derivados/protocolos/caso-001/` y cargarlo con `bd cargar`.
5. Registrar el hito en la base, con el acta ya confirmada en git:

```
python -m semaforo bd hito --tipo protocol_frozen --objeto CASO001_PRINCIPAL_V1 --acta docs/actas/<acta>.md --responsable <nombre>
```

6. Recién entonces generar las etiquetas del corpus principal (DEV24). La base rechaza abrir la prueba final si los hitos no están en orden.

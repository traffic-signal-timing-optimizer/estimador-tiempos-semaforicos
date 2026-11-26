Escrito para: el Product Owner y el equipo técnico. Explica por qué la base cambió la forma de identificar un escenario y una familia, qué se tocó y cómo se comprobó.

# Acta: la clave de un escenario en la base incluye su huella (D12 de DEV24/25)

**Fecha:** 2026-11-26. **Aprobó el PO:** el 2026-11-26, con la opción A2 (decisión sobre el análisis del 2026-11-25). **Versión del diseño:** 1.4.0-candidato (la anterior era 1.3.0).

## 1. El problema

La carga única de DEV24 y DEV25 se detuvo a los 4 minutos de la etapa 2. El conjunto de escenarios de DEV24 (112 escenarios) repite los nombres de 40 escenarios del conjunto de DEV16 y DEV20, con otra demanda y otra semilla (por ejemplo, `P1-N055-V01-S01`). La base identificaba cada escenario solo por su nombre, así que no podía guardar los dos.

| Hecho | Detalle |
|---|---|
| Los nombres repetidos no fueron una decisión | El plan de DEV24 (D3) pedía un conjunto nuevo e independiente. El programa que crea los escenarios los nombra por patrón, nivel y variante, sin decir de qué conjunto son. |
| Ningún dato está mezclado | Cada corrida guarda la huella de su escenario. Las 26 395 corridas se asignan a su escenario sin duda: 7 224 al conjunto de DEV16, 6 792 al de DEV24 con nombre repetido y 12 171 al de DEV24 con nombre único. |
| Fallo menor aparte | Al registrar el choque, la herramienta intentaba anotar un archivo que todavía no estaba registrado y fallaba con un error interno en vez de mostrar el motivo. |

## 2. La decisión (opción A2)

- **Clave del escenario:** `<nombre>@<12 primeros caracteres de la huella del escenario>`, por ejemplo `P1-N055-V01-S01@3f9a1c7d02ab`. La huella es la misma que ya guarda cada corrida.
- **Clave de la familia:** `<nombre>@<12 primeros caracteres de la huella del contenido de la familia>`.
- La huella sale del contenido, no del conjunto: el mismo escenario publicado en dos conjuntos es una sola fila, y dos escenarios distintos con el mismo nombre son dos filas.
- **La estructura de las tablas no cambia.** Cambia lo que vale la clave y su descripción en el diccionario. Las 11 tablas que se refieren a un escenario siguen igual.
- **No se rehace ninguna simulación ni ninguna métrica.** Los archivos de datos no se tocan.

Se descartaron: renombrar los 40 escenarios (obliga a repetir días de simulación), cargar DEV24 sin ellos (pierde más de un tercio del conjunto), una base aparte (dos bases que mantener) y sacar DEV16 y DEV20 de la base.

## 3. Cómo identifica cada archivo a su escenario

| Archivo | De dónde saca el escenario |
|---|---|
| Corrida | Su nombre y la huella que guardó al prepararse |
| Búsqueda y etiqueta | La huella de la traza. El piloto de DEV14, que no la guardó, usa el único escenario con ese nombre |
| Comparación (DEV20) | El archivo del escenario que la propia comparación declara |
| Selección del modelo | La partición de su conjunto |
| Comparadores | El único escenario con ese nombre |
| Métricas y conciliación | Nombre y huella, igual que la corrida |

Un nombre que está en dos versiones y que el archivo no aclara **no se adivina**: la unidad se rechaza con su motivo.

## 4. Qué se tocó

- `src/semaforo/bd/carga/identidad.py` (nuevo): las claves y el índice de escenarios publicados.
- La carga de escenarios, familias, particiones, corridas, búsquedas, comparaciones, selecciones y comparadores.
- El cálculo de métricas y su conciliación con los archivos, que tenían el mismo problema de nombres repetidos.
- `docs/bd/esquema.toml`, el diccionario y el SQL generado: descripciones de `escenario_id` y `familia_id`, y versión 1.4.0-candidato.
- Pruebas nuevas: `tests/unit/test_bd_identidad.py`, 7 pruebas.

## 5. Cómo se comprobó

- Las 163 pruebas de la base (`pytest -m bd`) pasan.
- Ensayo sin tocar la base, con los datos reales:
  - 153 escenarios indexados, 40 nombres repetidos, ninguna clave repetida entre conjuntos y 96 familias;
  - las 26 395 corridas encuentran su escenario (las 3 sin carpeta de entradas ya eran conocidas);
  - las 154 búsquedas, las 22 filas de comparación y los comparadores encuentran su escenario.

## 6. Lo que sigue

1. Preparar la base candidata (etapa 2, unas 20 horas).
2. Presentar las tres huellas al PO. La huella del esquema cambia respecto de 1.3.0 y hay que aprobarla.
3. Cambiar la base, conciliar (unas 10 horas) y cerrar DEV24 y DEV25.

La base vigente no se toca hasta que el PO apruebe las huellas. Mientras tanto, una carga contra ella se rechaza porque su esquema es el anterior, y la verificación de la base vigente puede avisar que su esquema ya no es el del código.

Escrito para: el Product Owner (qué queda por hacer después de la demostración y qué falta que decida) y el equipo técnico (cómo retomarlo).

# Pendiente de alta prioridad: que el modelo elija más planes

- **Orden del PO (2026-12-04):** «Necesito que lo pongas como un pendiente de alta prioridad para luego de la demo».
- **Estado:** **sin empezar.** No se simuló ni se cambió nada. Antes de la demostración no se toca el modelo activo, la base ni `datos/demo-asesor-dev26`.

## 1. Qué se propone

Dos cambios que van juntos:

1. **Ejemplos con otros repartos de tráfico.** En los de hoy, Javier Prado lleva entre 4 y 8 veces más autos que Los Frutales, y casi siempre gana el plan de 193 s.
2. **Otra forma de aprender.** Enseñarle la espera con cada uno de los 41 planes, y no solo cuál ganó. Los datos ya existen: son las 3 semillas de búsqueda.

**Solo agregar ejemplos no basta.** Con la forma de aprender de hoy, el ensayo repite el error de la mañana al 100 % (101 s/veh) de la [ampliación de la punta de la tarde](2026-12-04-ampliacion-punta-tarde.md).

## 2. Tráficos propuestos

Factores sobre la demanda de `ESC-SINT-001`. Después se lleva el total al nivel pedido (100 % = 5 340 veh/h). «E-O» es de este a oeste.

| Tráfico | JP E-O | JP O-E | Frutales S-N | Frutales N-S | Niveles útiles | Mejor plan estimado (ciclo) |
|---|---|---|---|---|---|---|
| Javier Prado tranquila, Los Frutales cargada | 0,5 | 0,5 | 1,6 | 1,6 | 30 a 60 % | 121 s |
| Los Frutales muy cargada | 1 | 1 | 2,5 | 2,5 | 40 a 75 % | 121 y 147 s |
| Javier Prado E-O con Los Frutales cargada | 1,2 | 0,5 | 2 | 2 | 40 a 70 % | 121, 147 y 179 s |
| Javier Prado O-E muy fuerte | 0,6 | 1,5 | 0,8 | 0,8 | 65 a 95 % | 193, 187 y 195 s |

En todos, Javier Prado sigue llevando más autos que Los Frutales, y de norte a sur circulan más que de sur a norte, como indicó el PO.

Se descartó reforzar solo los giros a la izquierda: las 4 entradas del modelo no los distinguen del tráfico de frente.

## 3. Evidencia que ya existe

**Es un ensayo de lectura: los escenarios nuevos usan esperas estimadas, no simuladas.**

- **Fórmula de espera por acceso,** ajustada a los 102 escenarios de entrenamiento, validación y ampliación (sin los de prueba). Sin haber visto Los Frutales cargado (P4), elige un plan a 2 s o menos del mejor en 20 de 22. Exagera la ventaja: prevé 13,2 s/veh y fueron 6,7.
- **Comparación dejando afuera cada familia** (demora de más frente al mejor plan, s/veh):

| | Clasificador de hoy | Con la espera de cada plan |
|---|---|---|
| 68 escenarios de entrenamiento: media / peor | 1,03 / 7,8 | 0,76 / 6,0 |
| Veces que elige 193 s en esos 68 | 57 | 34 |
| 12 de la tarde al 91–99 %, sin haberlos visto: media | 5,29 | 1,48 |
| Validación: media / peor | 1,02 / 9,2 | 0,67 / 9,2 |
| Los 68, al sumar los 12 y 72 estimados: media / peor | 3,54 / **101,1** | 0,41 / 5,0 |

**Límites:**
- La segunda forma de aprender se diseñó después de ver estos mismos datos. Hay que confirmarla con criterios fijados antes.
- Sus entradas se parecen a las de la fórmula que generó las esperas estimadas, así que la última fila la favorece.

## 4. Pasos y tiempos

| Paso | Mi trabajo | Máquina |
|---|---|---|
| 1. Prueba corta: 8 escenarios, 2 por tráfico. Si el mejor plan no cambia como se estimó, se para y se informa | 2 h | 0,7 h |
| 2. Los otros 40 escenarios | casi nada | 4 h |
| 3. Reentrenar con las dos formas y comparar, con criterios escritos antes de simular | 2 h | minutos |
| **Subtotal: modelo de prueba y respuesta con números** | **4 h** | **4,7 h** |
| 4. Si sale bien y el PO lo aprueba: programa, base de datos, prueba final nueva y activación (estimación gruesa) | 10 a 16 h | 19 a 23 h |

Los escenarios van en una carpeta propia, como `datos/ampliacion-p3`. Las familias de prueba de DEV26 no se usan. Un modelo nuevo exige escenarios y semillas de prueba que nadie haya usado.

## 5. Lo que falta que decida el PO

1. ¿Los cuatro tráficos son creíbles para ese cruce? Los Frutales llevaría hasta unos 1 070 veh/h, contra los 670 del día típico supuesto. Los que no lo sean se quitan.
2. OK para empezar con la prueba corta.

## 6. Cómo retomarlo

Guiones en borrador y sus salidas, en `datos/reportes/trafico-variado/` (fuera de git): `sur.py` (fórmula), `scan.py` (barrido de tráficos), `learn.py` (clasificador) y `reg.py` (espera por plan). Para repetir uno, desde la raíz del proyecto: `.venv\Scripts\python.exe datos\reportes\trafico-variado\reg.py datos\reportes\trafico-variado`. Para crear y etiquetar escenarios se parte de `scripts/ampliacion_p3.py`.

Escrito para: el Product Owner (qué se decidió antes de entrenar y por qué) y el equipo técnico (qué se programa y cómo se comprueba).

# Acta 2026-11-29: DEV25-M1 · opción A, plan y decisiones (antes de entrenar)

- **Pedido del PO:** «sí, apruebo la opción A, comienza con el trabajo».
- **Opción A** (acta `2026-11-29-dev25-m1-verificacion`, §5): agregar un tercer candidato, un XGBoost que elige un plan completo con las 4 entradas resumidas.
- **Regla de trabajo:** el PO dio el visto bueno para seguir de un paso a otro y pidió aprobación solo si sale algo no planificado.
- **ADR:** `docs/adr/ADR13-clasificador-de-planes.md`, que cambia la precisión 5 de ADR05 y D24 de DEV16.
- **Esta acta se publica antes de entrenar y de simular.** Las decisiones de abajo quedan fijadas sin ver el resultado del programa.

## 1. Comprobación previa: árboles `hist` o `exact`

El programa arma los árboles de XGBoost de regresión con el método `exact` (D16). El análisis de verificación usó el método por defecto de la librería, `hist`. Antes de programar, comparé los dos con los mismos datos, solo lectura (guion en la carpeta temporal de la sesión):

| Método | Dejando afuera cada familia: pérdida media | Errores de más de 5 s | Errores de más de 10 s | Peor caso | Validación, 3 semillas |
|---|---|---|---|---|---|
| Plan fijo 100/34/25/10 | 2,30 s | 13 | 5 | 22,7 s | pérdida 1,67 s |
| Clasificador, `hist` (4 configuraciones) | 0,80 a 1,04 s | 5 a 6 | 0 | 9,2 s | pérdida 1,02 s |
| Clasificador, `exact` (4 configuraciones) | 1,03 a 1,27 s | 6 a 7 | 1 | 20,5 s (P2-N050-V01) | pérdida 1,74 s |

- **`hist` con un hilo da exactamente lo mismo** que el método por defecto y que `approx`: 0 elecciones distintas.
- **`exact` cambia 2 elecciones de validación** (P2-N050-V01 y P3-N055-V02). En P2-N050-V01 elige 34/24/34/5 en vez de 100/34/25/10 y pierde 20,5 s.
- **Qué significa:** el clasificador mejora en promedio al plan fijo con cualquiera de los dos métodos, pero sus fronteras entre planes muy distintos son inciertas. Una demanda cerca de una frontera puede recibir un plan mucho peor.

**Corrección al acta de verificación (§3.8).** Decía «con 4 entradas no comete errores caros, en ninguna de las 4 configuraciones». Es impreciso:
- dejando afuera cada familia, tiene de 5 a 6 errores de más de 5 s (el mayor, 9,2 s); el plan fijo tiene 13;
- con `exact`, tiene uno de 20,5 s.

Lo correcto es: con `hist`, no comete errores de más de 10 s, y el plan fijo comete 5.

## 2. Decisiones

| # | Decisión | Motivo |
|---|---|---|
| A1 | **Nombres.** Entrenamiento y candidato: `xgboost_plan`. En el contrato del paquete: `xgboost_plan_choice` | Uno por cada nivel, como `xgboost` y `xgboost_per_output` |
| A2 | **Entradas:** solo el resumen de D11 (b), una por tramo variable. Si el conjunto no lo trae, no se entrena | Con las 115 entradas el clasificador es frágil (verificación, §3.8). El resumen sale de `case.json`: sirve para cualquier cruce |
| A3 | **Clases:** los planes distintos de las etiquetas de entrenamiento, en orden de sus duraciones. Con un solo plan no se entrena, porque equivale a la mediana. Si un bloque de la validación cruzada ve un solo plan, propone ese | Solo propone planes que ya ganaron. Con un orden fijo, el resultado se repite |
| A4 | **Configuraciones, fijadas ahora: 4.** Profundidad 2 o 3; 50 o 150 rondas; tasa 0,1; peso mínimo por hoja 2; sin submuestreo; L2 1,0; pérdida `multi:softprob`; árboles `hist` | Son las 4 de la prueba de estabilidad de la verificación, con el método que esta usó (sección 1) |
| A5 | **Reproducible:** semilla 16, un hilo, CPU; el clasificador se guarda en JSON nativo de XGBoost, nunca en pickle. Entrenar dos veces da los mismos archivos | D16 y ADR08 |
| A6 | **Elección de la configuración, solo con entrenamiento.** Los mismos 4 bloques por familia de D15. Se mide el error absoluto medio de los verdes del plan elegido frente a la etiqueta. Gana el menor; si otras quedan a 0,5 s o menos, gana la más simple: menos profundidad y luego menos rondas | Es la regla de D15, con la misma medida que la precisión de la selección. La validación no se usa aquí |
| A7 | **Propuesta:** el plan de mayor probabilidad. Ante un empate exacto, el primero del orden de A3. Después, la corrección de siempre (ADR06) | Determinista |
| A8 | **Selección con tres candidatos (D17 generalizada):**<br>1–2. Factibilidad y cobertura: sin cambios.<br>3. Demora media pareada en los pares de escenario y semilla que tienen todos los que siguen. Siguen los que quedan a 2 s o menos del mejor; los demás salen. Si queda uno, gana.<br>4. Precisión: igual, con 1 s.<br>5. Costo: gana el primero de este orden: mediana, XGBoost de regresión, clasificador | Con dos candidatos da exactamente lo mismo que antes, con el mismo registro. El orden de costo aplica «ante la duda, gana lo simple» y obliga al candidato agregado tarde a mostrar ventaja |
| A9 | **Intervalos (D20):** se agregan las diferencias del clasificador con la mediana, con XGBoost y con el plan actual. No deciden nada | D20 |
| A10 | **Contrato `model_manifest` 1.1.0:** admite `xgboost_plan_choice` y exige 1.1.0 para él. Los paquetes 1.0.0 siguen valiendo. La mediana y XGBoost se siguen armando en 1.0.0 | CONTRATOS: «toda regla nueva que cambie el contrato exige versión y migración». No hay archivos que migrar |
| A11 | **Base de datos:** el esquema no cambia ahora. La carga rechaza el nuevo algoritmo con su motivo, sin romper la reconstrucción. Las selecciones de dos candidatos se cargan igual que antes | Así lo dijo la opción A. El cambio de esquema va con la carga de M1 |
| A12 | **Corrida:**<br>- entrenar el clasificador con el conjunto de DEV25-M1;<br>- elegir entre los tres con `configs/seleccion/dev25-m1-a.json`, con una bitácora nueva;<br>- armar y verificar el paquete del clasificador y el del ganador.<br>Sin congelar ni activar nada. La prueba sigue cerrada | Unas 1 150 simulaciones, unos 35 min. Las de la mediana y XGBoost se repiten y dan lo mismo: las 182 semillas comunes coincidieron |
| A13 | **El código se guarda en git antes de producir datos** | Regla del proyecto |
| A14 | **Documentos:**<br>- ADR13;<br>- documento 01 (lista de ADR y aprendizaje);<br>- figura 8;<br>- lista de correcciones de TB2;<br>- CONTEXTO y memoria | El cambio de diseño se registra donde se describe el diseño |

## 3. Pasos y cómo se comprueban

| Paso | Contenido | Comprobación |
|---|---|---|
| 1 | Módulo nuevo `aprendizaje/plan_choice.py` y lector común de entrenamientos | Pruebas nuevas: clases, bloques, elección, reproducibilidad byte a byte, archivos alterados, pickle rechazado, QA15 |
| 2 | Selección con tres candidatos | Las pruebas de dos candidatos pasan sin cambios; pruebas nuevas con tres |
| 3 | Paquete, contrato 1.1.0, consulta (`plan estimate`), comandos y carga a la base | Pruebas del paquete, del contrato, de la CLI y de la carga |
| 4 | Batería completa: ruff, formato, pyright y pytest | Todo en verde |
| 5 | Commit del código; entrenamiento; selección; paquetes | Resultado frente a las cifras de la verificación |
| 6 | Acta de resultado, documentos e inspección final | Contra la documentación y el caso |

**Tiempo estimado:** mi trabajo, 12 a 20 h; máquina, 1 a 2 h (la selección, unos 35 min, y la batería de pruebas).

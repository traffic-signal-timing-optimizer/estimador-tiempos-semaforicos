Escrito para: el Product Owner y el equipo técnico.

# Acta 2026-11-29: DEV25-M1 · opción A, resultado con tres candidatos

- **Pedido del PO:** «sí, apruebo la opción A, comienza con el trabajo».
- **Plan y decisiones:** se fijaron antes de entrenar (acta `2026-11-29-dev25-m1-opcion-a-plan`, A1 a A14; ADR13).
- **Datos:** sintéticos, sin asesor.
- **Prueba final:** sigue cerrada.

## 1. Qué se hizo

| Paso | Resultado |
|---|---|
| Código | Commit `c44f1d6` (clasificador, selección con tres candidatos, contrato 1.1.0, paquete, comandos y carga a la base) y `de10c0f` (prueba de `plan estimate`). Sin push |
| Pruebas | **Batería completa:** 6 183 bien, 1 salto previsto y 2 fallas en `test_bd_reconstruccion.py`. Son la inestabilidad conocida de DEV29: al repetir el archivo, una vez falla otra prueba y la siguiente pasan las 18. Mi cambio no toca esa parte.<br>**Pruebas nuevas:** 27 unitarias y 7 de seguridad.<br>**Validador de contratos:** 44 comprobaciones bien |
| Entrenamiento del clasificador | `training-31f4aa2a3e9ceb0e`, carpeta `derivados/entrenamientos/caso-001/20261129T174942Z_3940b60d`.<br>Configuración `plan-d2-n050`, elegida solo con entrenamiento: error en la validación cruzada de 3,80 s (la mediana da 5,28 s en los mismos bloques); acierta 53 de 68 planes.<br>Elige entre 5 planes. Reentrenar da los mismos bytes |
| Selección (`configs/seleccion/dev25-m1-a.json`, commit `736c368`) | 88 propuestas admisibles y 910 simulaciones, de 12:50 a 13:21.<br>`selection-7ff5612453ca6c55`, carpeta `derivados/selecciones/caso-001/20261129T182135Z_149a66da` |
| Paquete del clasificador | `bundle-xgboost-plan-86fa58fd9fc8687a`, carpeta `derivados/paquetes/caso-001/20261129T182158Z_20b1473b`. Contrato 1.1.0; `model verify` válido. En borrador: sin congelar ni activar (`model active`: no hay modelo activo) |

## 2. Resultado (22 escenarios de validación, 13 semillas cada uno)

| | Mediana | XGBoost por tramo | Clasificador de planes | Plan vigente |
|---|---|---|---|---|
| Demora media (s/veh) | 45,78 | 46,10 | **45,27** | 74,90 |
| Error de los verdes frente a la etiqueta (s) | 6,33 | 5,19 | **3,88** | 13,63 |
| Semillas con colapso (de 286) | 2 | 1 | 2 | 1 |
| Propuestas | 22 aceptadas | 22 corregidas (redondeo) | 22 aceptadas | — |

**Gana el clasificador de planes, en el criterio 4 (precisión).**
- **Criterios 1 y 2:** los tres cumplen el 100 % de factibilidad y de cobertura.
- **Criterio 3, demora:** empatan los tres, porque quedan a menos de 2 s del mejor.
- **Criterio 4, precisión:** el clasificador se equivoca 1,32 s menos en los verdes que XGBoost; el margen es de 1 s.

**Diferencias de demora, con su intervalo** (solo informan, no deciden):

| Comparación | Diferencia (s/veh) | Intervalo |
|---|---|---|
| Clasificador menos mediana | −0,51 | −1,28 a 0,00 |
| Clasificador menos XGBoost | −0,83 | −1,89 a +0,08 |
| Clasificador menos plan vigente | −29,6 | −51,2 a −13,2 |

## 3. Comprobaciones con lo ya medido

- **La mediana y XGBoost dan exactamente lo mismo que en DEV25-M1:** las 858 semillas comunes son idénticas, y su demora y su error coinciden.
- **El clasificador repite lo medido en DEV24-M1:** sus 260 semillas que ya eran de finalistas (mismo plan, escenario y semilla) dan la misma demora.
- **Elige igual que el análisis de verificación** en los 22 escenarios.
- **Demora: 45,27 s en los 22 escenarios.** El análisis daba 45,61 s para esta configuración, pero solo en los 21 escenarios en los que ya había 13 semillas del plan elegido. Las dos cifras no se comparan directamente.

## 4. Qué significa (sin exagerar)

- **El clasificador gana por precisión, no por demora.** En validación es 0,5 s mejor que la mediana, y el intervalo no descarta que sea igual.
- **La validación no puede mostrar mucho más.** No tiene escenarios de P4 con tráfico alto, que es donde el análisis mostró que adaptarse ahorra unos 12 s. La medida independiente es la prueba final (DEV26).
- **Riesgos declarados (ADR13):**
  - se agregó después de ver la validación;
  - depende de cómo se arman los árboles: con `exact` aparece un error de 20,5 s;
  - comete de vez en cuando errores de más de 5 s: 5 a 6 de 90, frente a 13 del plan fijo;
  - solo elige planes que ya ganaron en entrenamiento.
- **Frente al plan vigente**, los tres candidatos bajan la demora unos 29 s por vehículo.

## 5. Pendientes

- **DEV26 (prueba final):** decidir qué alternativas se comparan. El «modelo» sería el clasificador, más la mediana y XGBoost por tramo como referencias. El código de evaluación ya lee cualquier entrenamiento.
- **Base de datos:** cambiar el esquema para admitir `xgboost_plan` y cargar todo lo hecho con M1. Hoy la carga lo rechaza con su motivo.
- **Documentos:** el Word del documento 01 no se regeneró. Los cambios de la tesis están anotados en `documentacion/correcciones-asesor-tb2-2026-11-24/plan-de-correccion.md` §9, sin aplicar.
- Push de los commits; DEV29 (arreglar la prueba inestable de la reconstrucción).

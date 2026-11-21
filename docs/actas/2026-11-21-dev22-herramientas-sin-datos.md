Escrito para: el Product Owner, que revisa lo que se adelantó de DEV22 sin datos reales.

# Acta 2026-11-21: DEV22 · herramientas que no necesitan datos reales

**Orden del PO:** «solo ejecuta lo que no necesite de data real, luego podemos corregir datos» (2026-11-21).

Con eso se hicieron las herramientas de las condiciones 2, 4, 6, 7 y 8 de DEV22 (acta de F0, sección 6). Las decisiones D5, D6 y D8 usan **las propuestas de DEV22 como valores por defecto**; todas se pueden cambiar después. El cargador de la base (condición 9) queda para cuando haya datos reales, para reconstruir la base una sola vez.

## 1. Qué se hizo

| Condición | Herramienta | Valor por defecto (corregible) |
|---|---|---|
| 2. De conteo a video y a quien contó | `data prepare --inventory --counted-by`. Cada conteo debe ser de un video del inventario y caer dentro de sus horas; si no, no se publica nada y se listan los periodos con problemas. El manifiesto guarda la huella de cada video usado y quién contó | — |
| 4. Control independiente y sorteado (D5) | `data control`: sortea, entre los periodos completos de unos aforos publicados, los que se recuentan. La lista se ordena antes del sorteo, así que la misma semilla da siempre lo mismo | 10 % de los periodos, mínimo 2 |
| 6. Días de ajuste y de comprobación (D8) | `data days-propose` propone y `data days-freeze` congela lo aprobado: la propuesta tal cual o un CSV corregido (`fecha;grupo`). **El candado:** un día que aparece dos veces, que no está en el inventario o que queda sin grupo impide congelar. Para DEV23 queda `read_day_assignment` y `require_group`, que no dejan calibrar con un día de comprobación (`SPLIT_LEAKAGE`) | 1 de cada 3 días a comprobación, sorteado por separado en laborables y fines de semana. Un tipo con un solo día va a ajuste, con aviso |
| 7. Plan medido en el video (D7, DEC03) | `data plan`: lee la hoja «Plan observado», calcula el verde de cada grupo y el ciclo (entre inicios del mismo grupo en ciclos seguidos) y los compara con el programa vigente de DEV03. Avisa de medidas fuera de los límites del caso, de videos con menos de 5 ciclos seguidos y de grupos sin medir. No lee las notas | — |
| 8. Medidas de la red (D6, DEC04) | `data measures`: publica las medidas de campo frente a la red, con su diferencia. La red no se cambia | `datos/casos/caso-001/medidas_de_campo.json`, con lo que diste en DEV14 F0-7: Javier Prado 800 m frente a 471 m en la red, Javier Prado de oeste a este 750 m, y Frutales 1,3 km frente a 1,13 km. Todas **por confirmar** |

## 2. Hallazgo: la leyenda de «Plan observado» se colaba en el CSV

La hoja tenía la lista de grupos de verde **debajo** de la tabla. Al guardarla como CSV con Excel, esas líneas se leían como medidas y la herramienta, con razón, las rechazaba.

**Corrección:**
- La leyenda pasó a la columna I, a la derecha de la tabla.
- `docs/plantillas/dev22/aforos_frutales.xlsx` se regeneró. Excel la abre con 272 fórmulas y ninguna da error.
- Repetida la prueba con tu Excel: un plan medido igual al programa da diferencia 0 en el ciclo y en los verdes, contra el programa real de DEV03 (ciclo de 206 s).

## 3. Pruebas

- **Nuevas:** 20, en `tests/unit/test_dev22_campo.py`.
  - El sorteo se repite igual y respeta su mínimo.
  - Los días laborables y los de fin de semana quedan en los dos grupos.
  - El candado rechaza un día en los dos grupos.
  - Una propuesta alterada no se congela (`HASH_MISMATCH`).
  - Los conteos deben calzar con el inventario.
  - El nombre de quien contó no puede ser una fórmula.
  - Se compara el plan con el programa y se avisa de las medidas fuera de límites.
  - Las medidas se registran con su diferencia.
  - Se prueban los comandos de días en la línea de comandos.
- **Batería `tests/unit` y `tests/security`:** 5 696 pasan y 1 se omite (la de siempre en Windows). Registro en `datos/evidencia/dev22-herramientas/puerta_codigo.log`. ruff y pyright, sin errores.

## 4. Lo que queda de DEV22 y depende de tus datos

1. **El inventario real.** Con él se ejecutan `data videos`, `data days-propose` y tu aprobación con `data days-freeze`.
2. **Los conteos.** Con ellos se ejecutan `data prepare --inventory --counted-by`, `data control` y, después, el recuento de control y `data quality`.
3. **El plan medido**, con `data plan`.
4. **Confirmar las medidas:** cómo y desde dónde se midieron.
5. **El cargador de la base y una sola reconstrucción** (D10), con tu aprobación de las tres huellas.
6. **La inspección final y el cierre (F5).**

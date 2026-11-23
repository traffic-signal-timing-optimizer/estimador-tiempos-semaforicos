Escrito para: el Product Owner, que pidió repetir el ensayo con una demanda que no sature el cruce y colas que quepan en la imagen.

# Acta 2026-11-22: DEV23 · ensayo sin saturar

**Orden del PO:** «repite el ensayo con una demanda sintética que no sature el cruce, con colas que quepan en la imagen». Después confirmó que 70 m por carril caben en la imagen.

## 1. Cómo se eligió la demanda

- **Sondeo:** la verdad se simuló una vez al 30 %, 35 %, 40 %, 45 %, 50 % y 60 % de la demanda de ESC-SINT-001. Hasta el 60 %, la cola crece en proporción a la demanda: se vacía en cada verde y el cruce no se satura.
- **Periodos:** 8, al 30 %, 34 %, 38 %, 42 %, 46 %, 50 %, 54 % y 58 %, cada uno observado **una sola vez**.
- **Colas de la verdad:** en Javier Prado de este a oeste, de 18 a 44 vehículos en 4 carriles, es decir, de 5 a 11 por carril (de unos 30 a 70 m). En el ensayo saturado llegaban a 168.
- **Todo lo demás, igual al ensayo con P1 a P4:** la verdad (`tau` 1,3, `minGap` 1,6, `accel` 2,0), 30 candidatos, 13 semillas y las reglas P1 a P4.
- **Código:** opción `--escalas` en `scripts/ensayo_calibracion.py` (commit `ade64ba`).

## 2. Resultados (3 120 corridas más 104 del piso, 0 fallas, 64 min con 6 en paralelo)

| Medida | Saturado (acta anterior) | **Sin saturar** |
|---|---|---|
| Puntuación de los valores iniciales | 0,496 | 0,073 |
| Menor puntuación | 0,447 (n.º 15) | 0,059 (n.º 18, 9.º por cercanía a la verdad) |
| Margen de ruido | 0,065 | 0,005 |
| Equivalentes | 15 de 30, con los iniciales | **5 de 30, sin los iniciales:** n.º 3, 7, 13, 18 y 19, que son el 4.º, 11.º, 5.º, 9.º y 3.º por cercanía a la verdad |
| Elegido | los iniciales | **n.º 7:** `tau` 1,375, `minGap` 2,36, `accel` 2,54 |
| Error de cola del elegido | — | 0,5 vehículos (los iniciales, 0,6; los peores, 11) |
| `tau` de los equivalentes | de 1,0 a 1,49 | **de 1,28 a 1,49** (verdad 1,3) |
| `minGap` de los equivalentes | de 1,0 a 2,7 | de 1,2 a 2,4 (verdad 1,6) |
| `accel` de los equivalentes | de 1,5 a 3,4 | de 1,5 a 2,8 (verdad 2,0) |

## 3. Lo que se aprendió

1. **Sin saturación, la calibración sí encuentra el tiempo de reacción.**
   - Los 5 equivalentes tienen `tau` entre 1,28 y 1,49, alrededor de la verdad (1,3).
   - Los valores iniciales (1,0) quedan **descartados**.
   - Ahora la cola es la que mejor distingue: su error va de 0,4 a 11 vehículos según el candidato.
2. **La distancia mínima y la aceleración siguen sin identificarse.** Sus rangos entre los equivalentes son casi tan anchos como los rangos de búsqueda. El elegido tiene `minGap` 2,36, lejos de la verdad (1,6). Con la cola y los volúmenes no alcanza para fijarlas.
3. **Advertencia sobre el margen de P3:**
   - La verdad misma, frente a esta observación de una sola realización, puntúa 0,089. Eso queda fuera del margen (0,059 + 0,005 = 0,064): con la regla actual, los parámetros verdaderos **no** serían equivalentes.
   - El margen mide cuánto cambia la puntuación entre realizaciones, pero no cuánto puede un candidato «acomodarse» a la realización observada.
   - Si en cambio se usara como margen el piso de ruido, entrarían 17 de 30 candidatos y volverían a ganar los valores iniciales, sin aprender nada.
   - **Recomendación:** mantener la regla de P3 y **informar el `tau` como un rango** (el de los equivalentes), no como un valor exacto. `minGap` y `accel` quedarían declarados como «no identificados con estos datos».
4. **El volumen sigue distinguiendo poco:** su error va de 7 % a 16 % entre todos los candidatos.

## 4. Qué significa para los datos reales

- Si en las horas observadas el cruce **no está saturado** y las colas caben en la imagen, se puede esperar ajustar bien el tiempo de reacción de los autos.
- En los periodos saturados, la cola sale de la imagen y esos ciclos no se cuentan. Por eso conviene que el ajuste tenga periodos de demanda media.
- `minGap` y `accel` necesitarían otra medida (por ejemplo, tiempos de recorrido por vehículo), que el software de video no entrega.

## 5. Evidencia

- Todo está en `datos/evidencia/dev23-sin-saturar/`:
  - `sondeo/`: el sondeo de niveles de demanda;
  - `ensayo/`: incluye `ensayo.json`, las observaciones de la verdad, las corridas, la bitácora y `resultado.json`;
  - `ensayo.log`.
- El guion del sondeo es `datos/evidencia/dev23-sin-saturar/sondeo_escalas.py`.

## 6. Decisión del PO y cambio hecho (2026-11-23)

- **Decisión del PO:** «de acuerdo, repórtalo como rango».
- **Cambio hecho:** el resultado de `calibrate run` publica, para cada parámetro, el rango entre los equivalentes y la parte del rango de búsqueda que cubre. Si cubre más de la mitad, queda **«no identificado con estos datos»**.
- **Con este ensayo:**
  - `tau`: de 1,276 a 1,489, cubre el 30 % → identificado;
  - `minGap`: cubre el 57 % → no identificado;
  - `accel`: cubre el 62 % → no identificado.
- **Pruebas:** 1 nueva. Batería: 5 722 pasan y 1 se omite. Registro en `datos/evidencia/dev23-sin-saturar/puerta_codigo_rangos.log`.

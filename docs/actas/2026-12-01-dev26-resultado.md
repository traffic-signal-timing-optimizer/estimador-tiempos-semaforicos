Escrito para: el Product Owner y el equipo técnico. Resultado de la prueba final de DEV26, leído después de abrirla.

# Acta 2026-12-01: DEV26 · resultado de la prueba final

- **Datos:** sintéticos (escenarios M1, sin calibrar). **Decide:** el PO con Claude, sin asesor. Ningún número de esta acta es evidencia del cruce real.
- **Apertura:** hito `hito-20261201T184040Z-53656ae0` (acta `2026-12-01-dev26-apertura`, commit `2a210e1`). Al abrir, la lectura pasó de 0 a 156 indicadores.
- **Experimento:** `DEV26-FINAL/20261201T175341Z_9ad046a1`, con 22 escenarios de prueba en 11 familias, semillas 3001 a 3013 y 286 pares por comparación.
- **Cómo se mide:**
  - La demora es la diferencia media del modelo menos la referencia, en segundos por vehículo. Un número negativo significa que el modelo demora menos.
  - El intervalo es del 95 %, con 2000 réplicas y semilla 26. Promedia semillas, luego escenarios de la familia, y después las familias con el mismo peso.

## 1. Comparaciones principales (E4)

| Modelo frente a | Diferencia de demora | Intervalo 95 % | Lectura |
|---|---|---|---|
| **Plan vigente** | **−17,5 s/veh** | −36,0 a −6,3 | El modelo demora menos; el intervalo queda entero por debajo de cero |
| **Mediana** | **−1,2 s/veh** | −3,0 a 0,0 | No se distingue en conjunto: el intervalo llega a cero |

### Plan vigente

- El modelo gana en 10 de 11 familias, por 4,5 a 14,5 s/veh. Pierde en una, `P3-N100`, por 4,3 s/veh.
- El promedio de −17,5 está inflado por una familia. En `P2-N090`, el plan vigente se satura (165 s/veh, frente a 60 con el modelo). Sin esa familia, la ventaja media es de unos −8,9 s/veh.
- Cola y detenciones van en el mismo sentido:
  - cola, −11,2 veh, con intervalo de −22,8 a −4,3;
  - detenciones, −0,10 por vehículo, con intervalo de −0,20 a −0,03.

### Mediana

- En 9 de 11 familias, el modelo elige **el mismo plan que la mediana**, y la diferencia es exactamente cero. Por eso el intervalo toca cero.
- Solo elige otro plan en dos familias de demanda P4:
  - en `P4-N035` gana por 4,5 s/veh;
  - en `P4-N100` gana por 8,3 s/veh.
- Coincide con lo visto en DEV25-M1: un plan fijo es casi óptimo en P1 y P2, y la adaptación se gana en la demanda P4 alta.

## 2. Comparaciones que se informan

| Modelo frente a | Diferencia de demora | Intervalo 95 % | Lectura |
|---|---|---|---|
| Búsqueda (el mejor plan encontrado escenario por escenario) | +3,1 s/veh | +0,7 a +6,5 | El modelo queda por detrás de la búsqueda. La distancia está casi toda en P3 alta: `P3-N100`, +16,9; `P3-N095`, +8,2 |
| XGBoost por tramo (exploratorio) | +1,1 s/veh | −1,1 a +3,8 | No se distinguen |
| Webster (`webster-solapes-v1`, parámetros v2 provisionales) | sin valor | — | **No aplicable en los 22 escenarios** |

### Webster

- Su fórmula da ciclos de 45 a 103 s, y el caso solo admite de 120 a 240 s. En dos escenarios, además, su verde no alcanza los mínimos.
- Como decidió DEV15 (D6) y repite E2, no se recorta ni se corrige: se informa como «no aplicable».

## 3. Calidad de las corridas

- **Simulaciones:** 1 027, todas terminadas.
- **Estado de las corridas:**
  - 951 limpias;
  - 68 con un incidente aislado;
  - 8 con atasco.
- **Los 8 atascos** se reparten entre varias alternativas, y ninguna los concentra:
  - plan vigente, 2;
  - mediana, 3, de los cuales 2 eran el mismo plan del modelo;
  - modelo, 2;
  - búsqueda, 1;
  - XGBoost, 1.

## 4. Conclusión para la tesis (con datos sintéticos)

1. **Frente al programa actual del cruce,** el clasificador de planes reduce la demora con un intervalo que no toca cero. La ventaja típica es de unos 9 s/veh por familia, y es mayor cuando el plan vigente se satura.
2. **Frente a la mediana,** no hay diferencia demostrable en conjunto. El modelo solo aporta en la demanda P4 alta, donde gana de 4 a 8 s/veh.
3. **El modelo queda a unos 3 s/veh del mejor plan encontrado.** La brecha está en P3 alta.
4. **Webster no sirve de referencia en este cruce con estas demandas,** porque da ciclos más cortos que los permitidos.

## 5. Lo que queda

- Todo vale solo para datos sintéticos. El cierre definitivo de DEV24 y DEV25 sigue esperando la calibración y los datos reales.
- La prueba se corrió una sola vez (E5) y no se repite.
- La base vigente es 1.6.0-candidato. Siguen guardadas tres copias anteriores, que no se borran sin el OK del PO:
  - `semaforo_anterior_20261201164133`;
  - `semaforo_anterior_20261130203046`;
  - `semaforo_anterior_20261127014017`.

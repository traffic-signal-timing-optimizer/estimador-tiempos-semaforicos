Escrito para: el Product Owner, que autorizó la simulación de diagnóstico, y el asesor.

# Acta 2026-11-27: H2 · diagnóstico con posiciones completas (la causa son las motos en la salida)

## 1. Lo que aportó el PO (2026-11-27)

Dos imágenes aéreas del cruce. No se guardan en el proyecto ni en git.

- **Imagen 1:** cuando Los Frutales pasa a verde, con tráfico moderado, hay unos 9 autos y 1 moto todavía dentro del cruce girando a la izquierda. No van en filas: ocupan una franja ancha y curva.
- **Imagen 2:** en la zona de espera del giro caben unos 28 a 30 vehículos, en 3 o 4 filas.
- **En la simulación caben unos 14 o 15.** Son 3 carriles de espera de 31 a 41 m (unos 109 m en total), a unos 7,5 m por auto. Queda anotado como posible defecto de la red con tráfico alto; no está probado.

- **Orden del PO:** «sí, te autorizo la simulación de diagnóstico».

## 2. Qué se hizo

- **Script:** `scripts/h2_diagnostico_fcd.py` (commit `5ebf75a`). Repite corridas ya hechas, con los mismos argumentos de SUMO, en una carpeta temporal fuera de `datos/`. Les agrega el registro de posiciones de **toda** la red.
- **Corridas repetidas:** 3 semillas de P1-N035-V02 con el plan actual y la red original que colapsaron en F1: 6002, 6003 y 6005.
- **Verificado:** las tres repeticiones dan **exactamente los mismos** teletransportes que las originales.
- **Resultado:** `datos/evidencia/h2-trafico-alto/f1d-diagnostico-fcd.json`.

## 3. Qué se vio (verificado)

1. **Cuando empieza el bloqueo, con la flecha del giro en verde:**
   - el vehículo de punta del segundo tramo es **una moto detenida en el borde final del carril** (posición 24,57 m de 24,57 m);
   - **la salida hacia Los Frutales norte está vacía**, en sus dos primeros tramos;
   - detrás de la moto se detienen todos los autos del giro: 8 en el segundo tramo y 6 esperando.
2. **El cruce siguiente** (el nodo al final del tramo de salida de 0,74 m) tiene una sola calle de entrada y nadie a quien ceder el paso. Después, la ruta sigue bien conectada. **No hay nada delante que la detenga.**
3. **En las 1 560 corridas de H2, los 281 vehículos sacados de la red en el segundo tramo del giro fueron todos motos.**
   - En 177 de las 333 corridas con algún teletransporte, el primero fue una moto en ese lugar.
   - Las motos son unos 2 de cada 25 vehículos de ese giro.
4. **La prueba directa,** en la carpeta temporal: se repitieron las mismas 3 corridas cambiando **una sola cosa**, que las motos avancen por el centro o por la derecha del carril en vez de moverse de lado con libertad (`latAlignment="arbitrary"`).

   | Corrida | Original | Motos al centro | Motos a la derecha |
   |---|---|---|---|
   | 6002 | 3 teletransportes | **0** | **0** |
   | 6003 | 3 | **0** | **0** |
   | 6005 | 4 | **0** | **0** |

## 4. Qué significa

- **El atasco de P1-N035-V02 lo provoca una moto que queda de costado al final del segundo tramo del giro y no puede seguir.**
- **Lo probable, no probado:** la salida tiene un tramo de 0,74 m donde un carril se desvía a la calle lateral (`522338131`). Una moto que llega desplazada hacia ese lado no tiene espacio para reacomodarse, y SUMO no la deja avanzar.
- Esto explica lo visto antes:
  - el ajuste de SUMO (V1) no la destrababa, porque no es un auto bloqueando el cruce;
  - el despeje no servía, porque la moto ya tenía permiso;
  - y el atasco depende del orden en que salen los vehículos, no de cuánto tráfico hay.
- **Lo que falta saber:**
  - si esto explica también los colapsos con tráfico alto, porque allí hay además otros sitios trabados;
  - y cuál de los dos arreglos posibles es mejor.

## 5. Dos arreglos posibles (necesitan el OK del PO)

| Arreglo | Qué cambia | A favor | En contra |
|---|---|---|---|
| **M1. Motos al centro del carril** | El tipo de vehículo «moto» en una copia de `tipos.json` | Probado en las 3 corridas; no toca la red | Las motos dejan de zigzaguear entre autos, que en Lima sí hacen. Cambia el comportamiento de las motos en todo el cruce, y eso afecta la calibración |
| **M2. Corregir la salida** | En una copia de la red, unir el tramo de 0,74 m con el siguiente, para que la separación hacia la calle lateral no quede pegada al cruce | Ataca la causa de fondo y deja a las motos como en la calle | Todavía no probado; cambia la red |

**Propuesta:** probar los dos en una sola prueba, con los mismos 10 escenarios, planes y semillas y los mismos criterios C1 a C4. Son 520 simulaciones, unos 22 minutos. Se adopta el que cumpla, prefiriendo M2 si los dos cumplen.

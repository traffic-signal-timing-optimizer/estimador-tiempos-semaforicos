Escrito para: el Product Owner y el equipo técnico. Deja fijado, antes de abrir la prueba final, qué se prueba, contra qué y cómo se lee el resultado.

# Acta 2026-11-29: DEV26 · F0 (decisiones de la prueba final)

- **Aprobó el PO (2026-11-29):** «sí, apruebo los seis puntos, sigue con el esquema».
- **Decisión previa del mismo día (opción A):** la prueba se abre recién después de cambiar el esquema de la base, cargar lo hecho con M1 y registrar los hitos «protocolo congelado» y «modelo congelado». Así la base certifica el orden (ADR07, ADR12).
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Prueba final:** sigue cerrada. Nada de esta acta se calculó mirando los escenarios de prueba.

## Lo que pide la documentación

- **HU12:** el modelo y cuatro referencias en las mismas condiciones (misma cohorte, red y fronteras); semillas finales separadas; Webster «no aplicable» identificado; fallos no reemplazados.
- **HU13:** viajes inconclusos y no insertados contados; error y diferencias verificados; desglose por acceso; costo inicial, de consulta y de evaluación.
- **DEV26:** escenarios reservados y realizaciones nuevas; conservar fallos, no aplicables y censura; **no retocar el modelo**.

## Las seis decisiones

| # | Decisión | Por qué |
|---|---|---|
| E1 | **El modelo es el clasificador de planes** (`model-xgboost-plan-1a3162a1c94eb525`, paquete `bundle-xgboost-plan-86fa58fd9fc8687a`), el que eligió la regla de selección. **No se reentrena** con entrenamiento más validación | Se prueba exactamente lo que se midió. La validación no tiene P4 con tráfico alto, así que reentrenar no le agrega lo que más le falta |
| E2 | **Referencias:** plan vigente, mediana, búsqueda y Webster (`webster-solapes-v1`, parámetros provisionales). **XGBoost por tramo** se informa solo como dato exploratorio, sin peso en la conclusión | Las cuatro de HU12. Webster «no aplicable» se informa así, sin recortar ni corregir (DEV15, D6) |
| E3 | **Los 22 escenarios de prueba** de la partición `da718bd47f338f99` (11 familias) con las **semillas 3001 a 3013**, la misma demanda para todas las alternativas. Fallos y colapsos se cuentan y no se reemplazan | Escenarios y semillas que nadie usó para entrenar ni para elegir |
| E4 | **Medida principal:** demora media por vehículo, comparada en pares (mismo escenario y semilla), con intervalo del 95 %. **Mejor** si todo el intervalo queda bajo cero; **empate** si contiene el cero; **peor** si queda entero sobre cero. **Comparaciones principales:** el modelo frente al plan vigente y frente a la mediana. **Se informa además:** distancia a la búsqueda, frente a Webster, error de los verdes frente a la búsqueda, semillas con colapso, resultado por patrón P1 a P4 (con atención a P4 alto), desglose por acceso y costos | Se fija antes de ver nada |
| E5 | **Una sola vez.** El modelo no se toca después de abrir la prueba. Si falla el programa que mide (no el modelo), se puede corregir y repetir solo si el arreglo no depende de los resultados, y queda escrito en un acta. Un empate o un resultado peor también es válido | DEV26 y ADR07. «El cierre funcional no exige ventaja científica» (HU12, HU13) |
| E6 | **El protocolo se congela con la nota** «datos sintéticos; decidido por el PO y Claude, sin asesor» | El resultado habla del cruce simulado, no todavía de Frutales real |

## Orden de trabajo

1. Cambio de esquema para admitir el clasificador y carga de lo hecho con M1 (incluye, antes, el arreglo de la prueba inestable de la reconstrucción, que ADR12 pide resolver «antes del próximo cambio real de base»).
2. Congelar el protocolo `CASO001_DEV24_M1`, la partición y el modelo, con sus hitos en la base.
3. Abrir la prueba (hito) y ejecutarla con `evaluate run` en modo final.

**Estimado de la prueba misma:** mi trabajo, 1 a 2 h; máquina, cerca de 1 h (unas 1 700 simulaciones; la selección hizo 910 en 31 minutos).

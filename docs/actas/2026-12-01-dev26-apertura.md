Escrito para: el Product Owner y el equipo técnico. Deja constancia de cómo se corrió y se abrió la prueba final de DEV26, antes de leer sus resultados.

# Acta 2026-12-01: DEV26 · apertura de la prueba final

- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Congelamientos previos** (acta `2026-12-01-dev26-hitos-congelamiento`, commit `287f097`):
  - `hito-20261201T170211Z-2500e198`: protocolo `CASO001_DEV24_M1`;
  - `hito-20261201T170613Z-f592cdce`: partición `split-da718bd47f338f99`;
  - `hito-20261201T171134Z-82cd3a17`: paquete `bundle-xgboost-plan-86fa58fd9fc8687a`, de la selección `selection-7ff5612453ca6c55`.

## 1. La corrida (una sola vez, E5)

- **Comando:** `evaluate run`, tipo `final`, con el experimento `configs/experimentos/dev26-final.json`. Lo corrió el código del commit `287f097`, de 17:16 a 17:53 UTC.
- **Simulaciones:** 1 027 de 1 027 terminadas, ninguna con error.
- **Comparación publicada:** `datos/derivados/comparaciones/caso-001/20261201T175341Z_9ad046a1`, con huella `9ad046a13054597c03346f870f02553e131c90c9c5f01383dcc00f26b8174869`.
- **Métricas:** 1 027 nuevas, ninguna sin medir ni con error.
- **Carga en la base:** `20261201T182537Z_67e048a8`, con 1 094 unidades cargadas y ninguna rechazada.
  - Las corridas quedaron en la etapa `final`.
  - El experimento `DEV26-FINAL/20261201T175341Z_9ad046a1` quedó con su partición, su paquete y su selección.
- **Cegado comprobado:** antes de esta apertura, el rol de lectura veía 0 indicadores finales.

## 2. Constancia

Al comprobar que la corrida había arrancado bien, Claude vio en pantalla las demoras de sus primeras 16 simulaciones: un escenario, dos planes. Para entonces todo estaba congelado con fecha y huella, y nada se cambió después. No hubo otra lectura de resultados antes de esta apertura.

## 3. Apertura

Con esta acta se registra el hito `test_opened` del experimento `DEV26-FINAL/20261201T175341Z_9ad046a1`, sobre la partición `split-da718bd47f338f99`. Los resultados van en el acta del resultado.

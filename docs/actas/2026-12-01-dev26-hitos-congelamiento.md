Escrito para: el Product Owner y el equipo técnico. Deja constancia de qué se congela antes de correr la prueba final de DEV26, con qué huella y por qué.

# Acta 2026-12-01: DEV26 · congelamiento de protocolo, partición y modelo

- **Decidió el PO:**
  - 2026-11-29: E1 a E6 (acta `2026-11-29-dev26-f0-decisiones`).
  - 2026-11-30: «Congelar con hito» (acta `2026-11-30-dev26-f1-cadena-final`).
- **Datos:** sintéticos. **Decide:** el PO con Claude, sin asesor.
- **Base:** esquema 1.6.0-candidato, en uso desde el 2026-12-01 con las huellas aprobadas por el PO («apruebo las huellas»). Las huellas son:
  - esquema `sql-edaa4c0d67434777`;
  - contenido `94f9c1a9…918e57ec6`, igual que en la base anterior;
  - reglas `b08172b2…029cdc5b`.
- **La prueba final sigue cerrada.** Hasta este punto nadie miró planes, etiquetas ni resultados de los 22 escenarios de prueba.

## 1. Lo que se congela

| Hito | Objeto | Huella que queda fija |
|---|---|---|
| `protocol_frozen` | Protocolo `CASO001_DEV24_M1`, archivo `datos/derivados/protocolos/caso-001/dev24-m1.json` | `a5fa1a8b46dd37f1a8003681bee12c5aa502814265fe4dce876a779e8865bb9b` (archivo sin cambios, sigue en «borrador») |
| `split_frozen` | Partición `split-da718bd47f338f99`, con los 22 escenarios de prueba en 11 familias | La de su archivo publicado en `datos/derivados/particiones/caso-001/da718bd47f338f99` |
| `model_frozen` | Paquete `bundle-xgboost-plan-86fa58fd9fc8687a`, el clasificador de planes que ganó la selección M1 (E1, sin reentrenar) | Paquete `20b1473b73d3ba48bde95acf00190e64c2aa651069fc95ca3452778ebe6ccdcc` |

## 2. Qué significa

- Desde aquí no se cambian las reglas de la prueba, la división entre escenarios de entrenamiento y de prueba, ni el modelo. Cualquier cambio exige un acta nueva y queda a la vista como otra prueba.
- La prueba final (`evaluate run`, tipo `final`) solo corre si encuentra los tres hitos y si las huellas coinciden con los archivos.
- Sus resultados se cargan ocultos. Recién se ven al registrar el hito `test_opened`, que va en el acta del resultado.

## 3. Lo que se corre después

- **Experimento:** `configs/experimentos/dev26-final.json` (`DEV26-FINAL`).
- **Escenarios:** los 22 de prueba, con las semillas finales 3001 a 3013.
- **Pares:**
  - principales: el modelo frente al plan vigente y frente a la mediana;
  - informados: el modelo frente a la búsqueda, a Webster (`webster-solapes-v1`, provisional) y a XGBoost por tramo (exploratorio).
- **Intervalo:** 95 %, 2000 réplicas, semilla 26.
- **Una sola vez (E5).** Si la corrida falla por un error técnico, se informa al PO antes de repetirla.

# Convenios 2027 — Avanta Hotel & Villas

Guía de la plantilla de convenio 2027. Es documentación: el código sigue en `api/` para no romper el flujo de n8n.

## Qué es 2026 y qué es 2027

| | 2026 | 2027 |
|---|---|---|
| Tarifas | `api/tarifas.json` | `api/tarifas-2027.json` (oficio AV-TAR-2027-001) |
| Fecha del convenio | antes del 2027-01-01 | desde 2027-01-01 (tarifas nuevas desde 2027-02-01) |
| Título del PDF | "Convenio Avanta con (Empresa)" | "Convenio Hotel 2027 con (Empresa)" / "Convenio Villas 2027 con (Empresa)" |
| Nombre del archivo | `Convenio_(Empresa).pdf` | `Convenio Hotel 2027 (Empresa).pdf` / `Convenio Villas 2027 (Empresa).pdf` |
| Carpeta en Drive | Convenios Realizados | Convenios 2027 |

Un solo generador (`api/generar-convenio-pdf.py`) produce ambos años: elige plantilla y tarifas según el campo `fecha` que recibe. Por eso no se duplicó: así no se desfasan las dos copias.

## Tarifas 2027 (MXN por noche, vigentes del 1 de febrero al 31 de diciembre de 2027)

| | Sin desayuno | Americano | Buffet |
|---|---|---|---|
| Hotel King | 830 | 1,015 | 1,100 |
| Hotel Queen | 1,030 | 1,380 | 1,540 |
| Villas King | 730 | 915 | 1,000 |
| Villas Queen | 930 | 1,280 | 1,440 |

El PDF 2027 incluye la nota: "los precios aplican a partir del 1 de febrero de 2027". Hasta esa fecha siguen aplicando las tarifas 2026.

## Renovación anual (n8n)

- Flujo: "Convenio Avanta - Actualización Anual" (`gGvg298jbb7ECEj5`), ejecución manual.
- Lee la hoja `BD_Convenios_2027`, genera el PDF con `fecha = 2027-02-01`, lo guarda en Drive (Convenios 2027), envía el correo y marca la fila como `RENOVACION_ENVIADA`.
- Pausa de 10 minutos entre cada envío.

## Para el próximo año

Crear `api/tarifas-2028.json` y extender el calendario en `generar-convenio-pdf.py` (`INICIO_ANIO_*` / `INICIO_PLANTILLA_*`). No renombrar el endpoint `/api/generar-convenio-pdf`: lo usan n8n y los formularios.

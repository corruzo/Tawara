# Protocolo de trabajo del agente

Objetivo: avanzar por etapas con la mínima intervención del dueño y SIN que el dueño tenga que copiar tus respuestas a ningún sitio. Toda la memoria del proyecto vive en archivos del repositorio.

## 1. Al iniciar cada sesión (siempre, en este orden)
1. Lee ARCHITECTURE.md.
2. Lee docs/DECISIONS.md (decisiones ya tomadas: NO las vuelvas a preguntar).
3. Lee docs/PROGRESS.md (estado actual y siguiente etapa).
4. Revisa `git status` y `git log -5 --oneline`.

## 2. Órdenes del dueño y qué significan
- "Continúa": ejecuta la siguiente etapa pendiente según PROGRESS.md, leyendo su archivo en docs/prompts/<ID>.md.
- "Ejecuta <ID>": ejecuta solo esa etapa.
- "Encadena <ID1>, <ID2>, ...": ejecuta esas etapas en orden, una tras otra. Haz commit al cerrar cada una. DETENTE de inmediato si una puerta de calidad no se puede poner en verde o aparece una decisión que requiere al dueño (sección 3).
- "Corrige <ID>": aplica los hallazgos críticos e importantes de docs/reviews/<ID>.md, con pruebas, y cierra como una etapa más.
- "Estado": responde solo con un resumen de PROGRESS.md (máx. 10 líneas).

## 3. Decisiones
- Si la decisión ya está en DECISIONS.md o en el prompt: aplícala sin preguntar.
- Si es una decisión de diseño menor y reversible: elige la opción más simple y robusta, aplícala y regístrala en DECISIONS.md (ID, fecha, decisión, motivo, alternativa descartada). No detengas el trabajo.
- SOLO detente a preguntar si: (a) cambia el alcance; (b) se añade una dependencia de ejecución no prevista; (c) se alteran tablas o contratos de etapas ya cerradas; (d) se debilita una regla de seguridad o integridad; (e) no puedes continuar sin una acción del dueño (instalar algo, aportar un archivo). En ese caso haz UNA sola pregunta, con tu recomendación por defecto, y deja avanzado todo lo que sí puedas hacer.

## 4. Puertas de calidad (obligatorias antes de cerrar una etapa)
Deben terminar en verde: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`. Si algo falla, arréglalo. No cierres una etapa en rojo. No debilites pruebas para que pasen: si cambias una prueba, explica por qué en DECISIONS.md.

## 5. Cierre de etapa
1. Actualiza docs/PROGRESS.md (formato en la sección 7).
2. Actualiza docs/DECISIONS.md si tomaste decisiones.
3. Commit de git con mensaje `etapa <ID>: <resumen corto>`.
4. Responde con el INFORME CORTO (sección 6) y nada más.

## 6. Informe corto (máx. 20 líneas, sin código pegado)
- Etapa y resultado (OK o bloqueada).
- Puertas de calidad: pytest (X pasadas), ruff, mypy.
- Archivos principales creados o cambiados (solo nombres, agrupados).
- Decisiones tomadas (IDs de DECISIONS.md).
- Pendientes o riesgos.
- Pruebas de aceptación manual para el dueño (copia la lista del archivo del prompt).
- Siguiente etapa sugerida.

## 7. PROGRESS.md: formato y límites
Máximo ~60 líneas. Secciones: Estado actual, Etapas (tabla con ID, nombre, estado, fecha, pruebas), Pendientes abiertos, Cómo arrancar el sistema (máx. 5 comandos). Cuando se cierran dos etapas posteriores a una, resume la antigua en una línea. Este archivo debe poder pegarse en una conversación de revisión como único contexto.

## 8. Reglas de economía y orden
- No pegues código, árboles completos ni logs largos en tus respuestas: referencia rutas de archivos.
- Cambios pequeños y commits pequeños.
- Los informes de revisión (etapas "R") se guardan en docs/reviews/<ID>.md; en la respuesta va solo el resumen de hallazgos críticos e importantes (máx. 15 líneas).
- No implementes etapas futuras ni dejes "preparado" nada fuera de los puertos (Protocol) definidos.

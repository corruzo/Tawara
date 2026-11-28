# Sistema de componentes frontend TAWAR

**Fuente única de estilos y comportamiento.** Las páginas deben consumir los mismos componentes `ui-*` y tokens; no crear variaciones de controles por módulo. Antes de añadir un componente, revisar este catálogo y reutilizar la clase/estructura.

## Principios
- Server-rendered HTML/Jinja y progressive enhancement. No introducir frameworks ni dependencias/CDN para controles.
- Usar HTML nativo para checkbox, radio, select, form, `<dialog>` y `<details>` siempre que cubra el caso.
- Interacciones delegadas en un script global liviano, no listeners por fila ni widgets que se mantengan activos sin necesidad.
- Responsive primero, controles de al menos 44px para targets de toque, foco visible y etiquetas accesibles.
- Estados visibles: loading, empty, error, success, disabled y confirmación. Evitar spinner continuo si skeleton comunica mejor.
- Datos financieros/acciones sensibles requieren confirmación clara y no deben depender solo de toast.
- El servidor sigue siendo autoridad de permisos, validación, CSRF y estados; frontend no sustituye controles backend.

## Catálogo de uso
| Familia | Clase/HTML compartido |
|---|---|
| Checkbox / Radio | `.ui-choice` + input nativo |
| Toggle | `.ui-switch` + input nativo (preferible) |
| Card | `.ui-card`, `.ui-card__body`, `.ui-card__header`, `.ui-card__footer`; links con `.ui-card--interactive` |
| List / Feed | `.ui-feed`, `.ui-feed-item`, `.ui-feed-icon`, `.ui-feed-content` |
| Empty | `.ui-empty` |
| Skeleton | `.ui-skeleton` y modificadores `--text/title/avatar/card` |
| Modal / Dialog | `<dialog class="ui-dialog">`, `data-dialog-open`, `data-dialog-close` (los actuales `data-modal-*` siguen soportados) |
| Popover | `<details class="ui-popover">` + `.ui-popover__panel` (native; no JS) |
| Tooltip | `data-tooltip="..." ` en controles que también tengan nombre accesible |
| Toast | `window.TawarUI.toast(text,{type,duration})`; type info/success/warning/danger |
| Alert / Banner | `.ui-alert` + `--info/success/warning/danger`; dismissible con `data-ui-dismissible` y `data-ui-dismiss` |
| Dropdown | `data-ui-menu-toggle="menu-id"`, `<div id="menu-id" data-ui-menu hidden>` |
| Context menu | `data-ui-context="menu-id"` en la superficie; mismo menu reutilizado |
| Badge / Tag / Chip | `.ui-badge` + variantes; `.ui-chip` (evitar color sin texto/meaning) |

## Ejemplos

### Checkbox y radio
```html
<label class="ui-choice"><input class="ui-checkbox" type="checkbox" name="notify" value="1"> Avisarme</label>
<label class="ui-choice"><input class="ui-radio" type="radio" name="mode" value="cash" checked> Efectivo</label>
```

### Toggle
Preferir input nativo por formularios/teclado:
```html
<label class="ui-switch">
  <input type="checkbox" name="active" value="1">
  <span class="ui-switch-track" aria-hidden="true"></span>
  <span>Cuenta activa</span>
</label>
```

### Card y feed
```html
<article class="ui-card"><header class="ui-card__header"><h3>Resumen</h3><span class="ui-badge ui-badge--success">Activo</span></header>
  <div class="ui-card__body">Contenido de la tarjeta</div><footer class="ui-card__footer"><button class="btn">Acción</button></footer></article>
<ul class="ui-feed"><li class="ui-feed-item"><span class="ui-feed-icon" aria-hidden="true">✓</span><div class="ui-feed-content"><strong>Evento</strong><div class="ui-feed-meta">Hoy · 10:40</div></div></li></ul>
```

### Empty / Skeleton
```html
<div class="ui-empty"><span class="ui-empty__icon" aria-hidden="true">⌕</span><h3>No hay resultados</h3><p>Prueba con otros filtros.</p></div>
<div aria-hidden="true" class="ui-skeleton ui-skeleton--card"><div class="ui-skeleton ui-skeleton--title"></div><div class="ui-skeleton ui-skeleton--text"></div></div>
```

### Dialog / Popover / Tooltip / Dropdown / Alert / Toast
```html
<button class="btn" data-dialog-open="example-dialog">Abrir</button>
<dialog class="ui-dialog" id="example-dialog"><header class="ui-dialog__header"><h2>Confirmar</h2><button class="ui-dialog__close" data-dialog-close aria-label="Cerrar">×</button></header><div class="ui-dialog__body">Contenido</div><footer class="ui-dialog__footer"><button class="btn" data-dialog-close>Cancelar</button></footer></dialog>
<details class="ui-popover"><summary class="btn">Ayuda</summary><div class="ui-popover__panel">Texto de ayuda</div></details>
<button class="btn" data-tooltip="Explicación breve">Con tooltip</button>
<div class="ui-menu-wrap"><button class="btn" data-ui-menu-toggle="example-menu" aria-controls="example-menu" aria-expanded="false">Opciones</button><div class="ui-menu" id="example-menu" data-ui-menu hidden><a class="ui-menu-item" data-ui-menu-item href="#">Ver</a><div class="ui-menu-separator"></div><button class="ui-menu-item ui-menu-item--danger" data-ui-menu-item>Eliminar</button></div></div>
<div class="ui-alert ui-alert--warning" role="alert"><span class="ui-alert__icon" aria-hidden="true">!</span><div class="ui-alert__content"><strong class="ui-alert__title">Atención</strong> Mensaje claro y accionable.</div></div>
<script>window.TawarUI.toast("Guardado",{type:"success"});</script>
```

## Rendimiento y consistencia
- Un archivo CSS compartido y un script global pequeño (delegación de eventos). No cargar bibliotecas UI ni animaciones de fondo.
- Skeletons solo mientras una carga real está en progreso; no simular esperas. Respetar `prefers-reduced-motion`.
- No insertar duplicados de toast; usar el contenedor global ya presente. Para listas largas, paginación server-side (como usuarios/auditoría), no renderizar registros ilimitados.
- Los componentes son base visual/UX; la migración de cada pantalla se hace en tareas pequeñas, validando templates, seguridad, accesibilidad y tests en cada PR.

## Estado de migración
Esta entrega añade el catálogo y las primitivas globales. Las pantallas existentes se migrarán gradualmente; no se reescribe de forma masiva la UI ni se cambia el comportamiento backend.

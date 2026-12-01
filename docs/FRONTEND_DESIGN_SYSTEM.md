# TAWAR — Frontend Design System & Component Contract

Este documento describe los patrones frontend **a implementar y mantener**. El HTML/Jinja server-rendered y progressive enhancement siguen siendo la arquitectura base. No incorporar framework, CDN ni librerías de UI pesadas para estas mejoras.

## Principios de implementación
- Mobile-first; touch target mínimo 44×44px (preferible 48px para acciones principales).
- HTML semántico y controles nativos siempre que sea posible.
- CSS tokens compartidos; no crear estilos únicos por pantalla sin una necesidad clara.
- JavaScript global liviano con event delegation; no listeners repetidos por cada fila.
- Backend manda: permisos, validación, CSRF, filtros y estado son autoridad server-side.
- No simular estados loading ni datos live. Skeleton sólo para fetch real.
- Foco visible, labels, keyboard support, Escape, reduced motion, contraste AA.
- Destructivas y acciones financieras requieren confirmación contextual, no toast como único aviso.

## Tokens
Fuente de verdad: `DESIGN.md`. CSS debe exponer tokens equivalentes para brand, accent, bg, surface, text, muted, border, status, radius, spacing, shadow, motion y touch.

## Componentes

### Buttons
Primary: una acción dominante por vista. Secondary: acciones de apoyo. Quiet: acción discreta. Danger: destructiva. Icon-only requiere aria-label y tooltip sólo si aporta.

### Input, select, checkbox, radio, switch
Label visible; help text opcional; error en contexto con aria-describedby. Focus-visible. Input de búsqueda admite clear. Switch sólo para setting binario inmediato y explícito.

### Card / Bento
Usar card como agrupación semántica de contenido, no decoración. Bento grid sólo para 2–5 módulos con prioridades distintas; evitar tamaños arbitrarios, cards anidadas y tarjetas duplicadas de KPI.

### Avatar
Un avatar por contexto de navegación. Iniciales de nombre real; fallback coherente. Menú de cuenta debe ser menu/dialog accesible; acciones visibles cuando se abre, no logout aislado en la página.

### Chips
`ui-chip`: filtros, selección o estado. Estados seleccionados con `aria-pressed`; filtros activos se pueden quitar individualmente y «Limpiar filtros» aparece sólo si hay filtros activos. No usar chips para texto estático.

### Menu / popover / tooltip
Menu contextual se abre con click, se cierra con Escape, click outside y navegación. Mantener focus. Tooltip no es reemplazo de label. Evitar mega-menu: no existe aún volumen de módulos que lo justifique.

### Dialog / bottom-sheet
Desktop: dialog nativo modal, ancho limitado, focus trap nativo, Escape, backdrop. Mobile: bottom sheet cuando el contenido es filtro/acción breve; formularios largos pueden ocupar página completa. No duplicar diálogo y sheet en DOM si el contenido puede compartirse.

### Snackbar / toast
API actual `window.TawarUI.toast(message,{type,duration})`. Tipos info/success/warning/danger. Agrupar notificaciones repetidas, evitar toast en cada evento SSE. Toast es feedback breve, no error de formulario persistente. Debe ser dismissible y anunciar role=status/alert según severidad.

### Alert/banner
Para errores que requieren acción, estado offline/reconexión, seguridad y warnings persistentes. Icono + título opcional + texto/acción; color no es única señal.

### Table / list / pagination
Desktop: columnas con prioridad y ancho controlado. Mobile: cards por registro cuando hay acciones y datos múltiples; en otro caso scroll sólo dentro de wrapper. Paginación server-side para listados largos. Row menu evita 3–5 botones por fila.

### Timeline / activity feed
Para eventos cronológicos: actor, verbo, objeto, timestamp local, metadata opcional. Agrupar por día. Audit data permanece del servidor y no se convierte en un feed decorativo.

### Search / autocomplete
No reemplazar selects pequeños. Para datasets largos: búsqueda con debounce, cancelación de petición anterior, resultados limitados, keyboard arrows/Enter/Escape, loading/error/empty y no exponer resultados fuera del permiso del usuario. Implementación requiere endpoint existente o nuevo aprobado.

### FAB
Sólo una acción dominante en una pantalla móvil cuando CTA principal está lejos del alcance/scroll. Debe tener texto o aria-label, no tapar controles ni safe-area.

### Pull-to-refresh
Sólo páginas con GET seguro, sin form/edición activa. Respetar scroll superior, pointer/touch, evitar refresh browser, mostrar indicador, mantener opción de botón refresh y no actualizar cuando el usuario interactúa con modal o input.

### Live/SSE
El proyecto ya tiene SSE en `static/js/realtime.js` y estado de conexión. Preservar el mecanismo y mejorar agrupación/foco. Nunca sustituir región mientras contiene input con foco, dialog abierto o cambios locales no guardados. Notificación de evento debe ser agrupada y no intrusiva.

### Empty / loading / skeleton
Empty state incluye explicación corta y acción útil. Loading sólo durante operación real. Skeleton replica la forma del contenido y no produce layout shift innecesario. Error tiene retry cuando el retry es seguro.

## Auditoría inicial de interfaz (repo main, 1 dic 2026)
Observaciones del estado actual del código:
- Ya existe sidebar autenticada, perfil desplegable, estado SSE, modal nativo, toast y algunas primitives.
- La guía anterior enumera varios componentes como «propuestos» pero no implementados; evitar asumir su existencia.
- Dashboard tiene avatar/identidad, eyebrow, rol y estado local redundantes; copy introductorio y tarjetas de acceso pueden compactarse.
- CSS del dashboard aplica un gradient y sombras que no corresponden a la dirección sobria; el grid está limitado a 2 columnas, mientras los módulos de guía ocupan espacio vertical.
- Responsive mobile altera sidebar mediante hover/focus y reglas repetidas; sustituir por navegación mobile deliberada (drawer/bottom-sheet), no ocultar texto al hover.
- Design docs no coinciden del todo: `DESIGN.md` declara 720px, la guía frontend recomienda mobile-first, los estilos tienen varios breakpoints. Normalizar breakpoints/tokens.
- Menú de perfil y modales ya existen; refinarlos y reutilizarlos en vez de añadir duplicados.
- No se encontró motivo funcional para un mega-menu en la navegación actual (pocos destinos); preferir drawer sencillo.
- Pull-to-refresh y autocomplete no se deben añadir globalmente sin identificar páginas/endpoints seguros.
- Las páginas de administración tienen listados; revisar en el siguiente paso la densidad de filas, filtros, acciones repetidas y conversiones mobile.
- Mantener backend sin cambios en el rediseño visual salvo que una función real (autocomplete/live refresh) necesite un endpoint específico.

## Reusable classes / contracts
Las clases existentes `.ui-choice`, `.ui-empty`, `.ui-badge`, `.ui-alert--*`, `.ui-toast`, `.ui-loading-message` y `.app-modal` son parte del baseline. No agregar variantes sin actualizar esta guía y tests visuales.

## Delivery sequence
1. UI-01 shell/nav/sidebar/profile/locked/setup responsive + tokens.
2. UI-02 global components and interactions (chips, sheet, menu, snackbar, autocomplete contract).
3. UI-03 dashboard content hierarchy and bento.
4. UI-04 admin users responsive, filtering and row action menu.
5. UI-05 audit timeline/filtering/live updates.
6. UI-06 mobile finishing and validation.

## Acceptance checklist
- [ ] No global horizontal overflow at 360px, 390px, 768px, 1024px or desktop.
- [ ] Sidebar/nav is full viewport height on desktop; user/profile pinned bottom.
- [ ] Mobile navigation is deliberate and operable with keyboard and touch.
- [ ] Primary CTA clear, redundant copy/badges/avatars removed.
- [ ] Every action has focus, disabled, loading and feedback state as applicable.
- [ ] Touch targets at least 44px.
- [ ] Dialog/sheet can close via Escape and backdrop; focus returns to trigger.
- [ ] Live events do not overwrite focused inputs or active dialogs.
- [ ] Reduced motion supported.
- [ ] Tests + manual viewport check done; backend/security regressions absent.

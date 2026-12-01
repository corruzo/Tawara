# TAWAR — Design system y dirección de interfaz

> Documento rector de UX/UI. La implementación debe seguir este documento y la guía de componentes en `docs/FRONTEND_DESIGN_SYSTEM.md`. Priorizar claridad operativa sobre decoración. Mantener el sistema offline-first y server-rendered.

## 1. Dirección visual

**TAWAR debe sentirse como un producto de gestión comercial moderno, sólido y ágil.** Referencias de calidad: Anthropic (tipografía y calma visual), Meta (claridad de navegación y patrones familiares), ClickUp (densidad configurable y acciones contextuales), sin copiar marcas, layouts ni assets.

- Identidad: navy profundo + naranja TAWAR como acento funcional, fondos neutros cálidos, superficies blancas.
- No usar gradients decorativos, glassmorphism, sombras pesadas, iconos emoji como iconografía de interfaz, ni animaciones que distraigan.
- Usar iconos SVG consistentes (stroke), no símbolos improvisados, ni flechas decorativas repetidas.
- El color indica estado/acción; no debe ser la única señal.
- Lenguaje breve, humano, directo. Eliminar textos que describen lo obvio, duplican títulos o narran el funcionamiento técnico.
- La interfaz debe ser usable con teclado, lectores de pantalla, touch y reduced motion.

## 2. Tokens

### Colores
| Token | Valor | Uso |
|---|---|---|
| `--color-brand-950` | `#0B1F3A` | Navegación / marca oscura |
| `--color-brand-900` | `#102A4C` | Superficie de navegación |
| `--color-brand-700` | `#24558A` | Enlaces, foco, elementos secundarios |
| `--color-accent-600` | `#F36B16` | CTA primario, selección, indicador activo |
| `--color-accent-100` | `#FFF0E5` | Fondo de acento |
| `--color-bg` | `#F4F6F8` | Fondo de aplicación |
| `--color-surface` | `#FFFFFF` | Cards, formularios, menús |
| `--color-surface-muted` | `#F8FAFC` | Superficie secundaria |
| `--color-text` | `#152238` | Texto primario |
| `--color-muted` | `#647184` | Texto auxiliar |
| `--color-border` | `#DFE6ED` | Bordes / divisores |
| `--color-success` | `#157A55` | Confirmación |
| `--color-warning` | `#A15C07` | Advertencia |
| `--color-danger` | `#B42318` | Riesgo / error |

Reglas: mantener contraste WCAG AA para texto normal; no usar muted para contenido esencial; estados de éxito/error combinan icono, texto y color.

### Tipografía y escala
- Familia local: Inter si está instalada, fallback `Segoe UI, system-ui, sans-serif`. No depender de CDN.
- Escala: 12 meta, 14 cuerpo compacto, 16 cuerpo, 20 sección, 24–28 título de página, 32 máximo para páginas operativas.
- Peso: 400 cuerpo, 500 UI, 600 encabezados de componente, 700 títulos/acciones.
- Line-height: 1.45–1.6 cuerpo, 1.15–1.25 títulos. Evitar mayúsculas largas y letter-spacing excesivo.

### Espaciado, bordes y movimiento
- Escala de espacio de 4px: 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48.
- Radios: 8px controles; 12px paneles; 16px contenedores destacados; pills sólo para estados/chips.
- Bordes 1px; sombras sólo para superficies elevadas (popover, dialog, snackbar).
- Transiciones 120–200ms, únicamente cambios de estado/posición. Respetar `prefers-reduced-motion`.

## 3. Layout responsive

### Desktop (>= 1024px)
- Sidebar fija/pegajosa, altura viewport (`100dvh`), nunca deja un hueco al fondo.
- Navegación con icono + texto; perfil, estado local y acciones de cuenta al fondo.
- Área de trabajo con ancho fluido, max-width contextual, no centrar tablas estrechas dentro de grandes espacios vacíos.
- Dashboard usa Bento grid sólo cuando los módulos tienen importancia y datos reales distintos.

### Tablet (721–1023px)
- Sidebar compacta o drawer; no sacrificar ancho de contenido.
- Controles táctiles >=44px.
- Menús y modales con ancho adaptado; tablas pueden convertirse en tarjetas cuando la información lo justifique.

### Mobile (<=720px)
- Topbar compacta: marca, acción de navegación/menu y perfil/acciones relevantes.
- Menú de navegación en drawer o bottom-sheet; cerrar al navegar, Escape y al tocar fuera.
- No mantener navegación desktop reducida a iconos en una franja. Evitar que sidebar hover/focus altere accidentalmente el layout móvil.
- Formularios en una columna; CTAs primarios accesibles y, cuando proceda, FAB para una única acción principal.
- Tablas: priorizar tarjetas/resumen por fila; si es imprescindible tabla, scroll horizontal dentro del contenedor, no en toda la página.
- Bottom sheet para filtros/acciones contextuales, con fallback dialog nativo.
- Safe areas `env(safe-area-inset-*)`, teclado móvil y alturas dinámicas.

## 4. Patrones de interacción

Implementar sólo donde resuelven una necesidad real:
- **Navbar + menú móvil:** navegación por drawer/bottom-sheet, estado activo y accesibilidad.
- **Mega menu:** no aplica al sistema pequeño actual. Reconsiderar si se agregan módulos operativos; usar grupos claros, no mega-menu por decoración.
- **Bento grid:** dashboard con resumen, estado y accesos, priorizando tareas; no tarjetas para cada dato.
- **Filter chips:** filtros activos/removibles; chips no reemplazan filtros completos ni estados.
- **Avatar:** único en sidebar/topbar; iniciales derivadas del nombre y menú contextual de perfil.
- **Timeline/feed:** auditoría, movimientos y actividad, con actor, acción, hora y contexto; no usar en navegación.
- **Autocomplete:** búsquedas de productos/personas cuando el volumen hace lento el select; debounce, teclado, loading, empty y error, sin filtrar datos sensibles fuera de permisos.
- **Bottom sheet:** filtros y acciones móviles; no convertir todos los modales.
- **FAB:** una acción principal en contexto móvil (p. ej. crear registro), nunca múltiples FABs.
- **Snackbar/toast:** feedback no crítico, con acción opcional y tiempo razonable. Errores críticos quedan visibles en página y requieren resolución.
- **Pull-to-refresh:** sólo páginas que soportan actualización GET idempotente y que tengan un indicador de frescura; desactivar cuando haya formularios abiertos, scroll nested o datos que podrían sobrescribir cambios. Botón de actualizar accesible como alternativa.
- **Live updates:** usar SSE existente con estado conectado/reconectando; no lanzar toast por cada evento, agrupar cambios y no reemplazar DOM con foco, modal o edición activa.
- **Skeleton:** sólo durante carga real, no como animación artificial.
- **Tooltip:** sólo para iconos/acciones sin label, nunca ocultar información necesaria.

## 5. Componentes y estados

Componentes base: button (primary/secondary/quiet/danger), input, select, checkbox, radio, switch, card, badge, chip, menu, popover, dialog, bottom-sheet, table, list/feed, timeline, empty-state, skeleton, alert/banner, snackbar/toast, pagination, avatar, search/autocomplete.

Cada componente define estados: default, hover, focus-visible, active, disabled, loading, success, error; targets táctiles >=44px; feedback inmediato; manejo de teclado; aria labels; reduced motion.

## 6. Jerarquía por página

- **Dashboard:** saludo mínimo; título y tarea siguiente; estado local discreto; accesos principales; datos sólo si existen y son accionables. Eliminar rol duplicado, avatar duplicado, eyebrow redundante, párrafos de instrucciones genéricas y tarjetas repetidas.
- **Personal:** título + descripción corta + CTA Nuevo usuario; filtros/contadores sólo si sirven; tabla con nombre/avatar, username, rol, estado, fecha y menú contextual. Crear/editar en modal. Confirmar acciones destructivas; no duplicar acciones en botones y fila.
- **Auditoría:** resumen de integridad; filtros por periodo, actor y tipo (chips de filtros activos); timeline/listado legible; paginación; refresco live agrupado; verificación con loading/result visible. Evitar metadatos técnicos sin explicación y bloques densos.
- **Login/locked/setup:** una acción central, copy corto, estados de error cerca del campo, sin paneles duplicados ni saltos de layout al cargar.

## 7. Elementos que evitar / eliminar
- Eyebrow y punto decorativo repetidos encima de cada heading.
- Rol en badge cuando ya está presente en perfil/sidebar.
- Avatar duplicado en sidebar y cabecera de la página.
- Textos introductorios genéricos («elige una tarea para continuar») si el título ya comunica.
- «Volver al panel» en páginas accesibles desde navegación global.
- Cards con bordes, fondos y sombras simultáneos; tarjetas que sólo envuelven una lista.
- Botones de acción duplicados (toolbar y cada fila) sin motivo.
- Iconos/arrows decorativos sin función.
- Scroll vertical/horizontal provocado por padding, min-width o alturas fijas innecesarias.
- Modales enormes para formularios simples; usar página o sheet según contexto.
- Toasts para fallos que el usuario necesita corregir; mostrar error persistente.
- Animaciones, skeletons, refresh y live notifications que simulan actividad o generan ruido.

## 8. Estrategia de implementación

1. **UI audit + shell:** reparar base layout, navegación desktop/mobile, profile, locked screen, overflow, tokens y accesibilidad.
2. **Component foundation:** componentes globales, dialog/sheet, menus, chips, snackbar, states, focus.
3. **Dashboard:** Bento grid útil, tareas prioritarias, eliminar redundancia.
4. **Personal + Auditoría:** patrones uniformes, filtros, tabla/card responsive, timeline, live updates sin sobrescritura de interacción.
5. **Mobile polish:** touch targets, safe areas, drawer/sheets, keyboard, refresh selectivo, performance.
6. **Validation:** pruebas de template/route, seguridad/CSRF, Playwright viewports 360×640, 390×844, 768×1024, 1024×768 y 1440×900; teclado, reduced-motion, SSE reconnect; no regresiones backend.

No rediseñar backend ni inventar datos para alimentar widgets. Cualquier funcionalidad visual debe apoyarse en endpoint/estado real y mantener los permisos del servidor.

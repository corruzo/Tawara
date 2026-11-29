# TAWAR — Sistema de Diseño (`DESIGN.md`)

Basado en la estética corporativa sobria de **Empresas Polar · 1.000 Empresas** (`polar1000empresas.com`), adaptado a un sistema de gestión local **100% offline**.

---

## 1. Principios de Diseño

1. **Sobriedad institucional, cero estética genérica de IA**
   - No usar *eyebrows* con puntos de color encima de los títulos (`● PANEL DE TRABAJO`).
   - No colocar placas o *badges* de rol redundantes junto al saludo (`PROPIETARIO`).
   - No duplicar avatares ni iniciales dentro del encabezado de página si ya están en la barra lateral.
2. **Claridad operativa para el dueño y el personal**
   - Lenguaje directo, humano y sin jerga técnica.
   - Jerarquía limpia: título claro, subtítulo breve y acciones directas.
3. **100% Offline-First**
   - Sin dependencias obligatorias de fuentes o CDNs externos; toda la tipografía usa pilas locales limpias con respaldo del sistema.
4. **Adaptabilidad real (Laptop, Tablet y Teléfono)**
   - En escritorio/laptop: barra lateral fija de `100dvh` sin huecos ni franjas inferiores; el perfil del usuario y sus opciones se ubican abajo y abren hacia la derecha.
   - En móvil/tablet (`<= 720px`): barra superior compacta a ancho completo (`width: 100%`), navegación centrada y menú de usuario a la derecha.

---

## 2. Tokens de Color

Inspirados directamente en los tokens de `polar1000empresas.com`:

| Token | Valor | Uso |
| :--- | :--- | :--- |
| `--color-polar-navy` | `#00338d` | Color institucional principal, títulos y foco |
| `--color-polar-blue` | `#003b71` | Superficies oscuras de guía / contraste |
| `--color-polar-sky` | `#009fda` | Acento informativo secundario |
| `--color-accent` | `#c8a84b` | Acento dorado sobrio para detalles puntuales |
| `--orange-600` | `#f36b16` | Acción principal (botones primarios e indicador activo) |
| `--bg` | `#f5f5f7` | Fondo general (`--color-gray-light`) |
| `--surface` | `#ffffff` | Tarjetas, tablas y barra lateral |
| `--text` | `#111827` | Texto principal (`--color-near-black`) |
| `--muted` | `#6b7280` | Texto secundario (`--color-gray-text`) |
| `--line` | `#e5e7eb` | Bordes y divisores nítidos de `1px` |

---

## 3. Tipografía y Geometría

- **Interfaz (`--font-ui`)**: `"Outfit", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif`
- **Display opcional (`--font-display`)**: `"Instrument Serif", Georgia, serif`
- **Radios**:
  - Controles, inputs y botones: `8px` (`--radius: 0.5rem`)
  - Tarjetas y paneles: `12px`
  - Sin sombras pesadas; separación mediante borde `1px solid var(--line)` y sombra sutil (`0 1px 3px rgba(17, 24, 39, .05)`).

---

## 4. Estructura del Shell Autenticado

- **`.app-shell`**: `display: flex; min-height: 100dvh; width: 100%;`
- **`.app-sidebar`**: `position: sticky; top: 0; height: 100dvh;` en escritorio, con marca arriba, navegación en el centro y `.sidebar-bottom` (`margin-top: auto`) con el perfil y estado operativo.
- **`.app-main--authenticated`**: `display: flex; flex-direction: column; min-height: 100dvh;` con `.app-footer` al final del flujo dentro del área principal para eliminar cualquier espacio muerto o franja inferior.

---

## 5. Reglas de Scroll, Tablas y Tooltips

- **Cero scrollbars horizontales visibles**: las tablas (`.table-wrap`, `.user-table`) deben ajustarse al ancho disponible en escritorio/laptop (`min-width: 0; width: 100%; overflow: visible`) sin generar barras de desplazamiento horizontales.
- **Desplazamiento táctil limpio en móvil (`<= 720px`)**: si una tabla ancha requiere desplazamiento táctil horizontal en pantallas pequeñas, se habilita `overflow-x: auto` pero ocultando la barra nativa (`scrollbar-width: none`, `-ms-overflow-style: none`, `::-webkit-scrollbar { display: none }`).
- **Tooltips sin desbordamiento**: los `[data-tooltip]` en la columna derecha de acciones (`.row-actions`) se anclan al borde derecho (`right: 0; left: auto`) para no generar desbordamiento horizontal ni cortarse.

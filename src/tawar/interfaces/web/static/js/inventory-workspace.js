"use strict";
(() => {
    let controller = null;
    const normalizeSearch = (value) => String(value || "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLocaleLowerCase();

    const initialize = () => {
        if (controller) controller.abort();
        controller = new AbortController();
        const {signal} = controller;
        const tabs = Array.from(document.querySelectorAll("[data-inventory-tab]"));
        const panels = Array.from(document.querySelectorAll("[data-inventory-panel]"));
        const activate = (name, focus = false) => {
            tabs.forEach((tab) => {
                const active = tab.dataset.inventoryTab === name;
                tab.classList.toggle("is-active", active);
                tab.setAttribute("aria-selected", String(active));
                tab.tabIndex = active ? 0 : -1;
                if (active && focus) tab.focus();
            });
            panels.forEach((panel) => { panel.hidden = panel.dataset.inventoryPanel !== name; });
        };
        tabs.forEach((tab, index) => {
            tab.addEventListener("click", () => activate(tab.dataset.inventoryTab), {signal});
            tab.addEventListener("keydown", (event) => {
                if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                let next = index;
                if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
                if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
                if (event.key === "Home") next = 0;
                if (event.key === "End") next = tabs.length - 1;
                activate(tabs[next].dataset.inventoryTab, true);
            }, {signal});
        });
        if (tabs.length) activate(tabs[0].dataset.inventoryTab);

        const movementForm = document.querySelector("[data-movement-form]");
        const movementTitle = document.getElementById("movement-title");
        const movementStock = document.querySelector("[data-movement-current-stock]");
        const movementType = document.getElementById("movement-type");
        const movementQuantity = document.getElementById("movement-quantity");
        const movementReason = document.getElementById("movement-reason");
        document.addEventListener("click", (event) => {
            if (!(event.target instanceof Element)) return;
            const trigger = event.target.closest("[data-stock-movement]");
            if (!trigger || !movementForm) return;
            const product = trigger.dataset;
            const productId = product.productId || "";
            movementForm.action = "/inventory/catalog/" + encodeURIComponent(productId) + "/movement";
            if (movementTitle) movementTitle.textContent = "Movimiento · " + (product.productName || "Producto");
            if (movementStock) movementStock.textContent = (product.productStock || "0") + " " + (product.productUnit || "");
            if (movementType) movementType.value = "in";
            if (movementQuantity) movementQuantity.value = "";
            if (movementReason) movementReason.value = "";
        }, {capture: true, signal});

        const categoryDialog = document.getElementById("category-products-modal");
        const categoryTitle = document.getElementById("category-products-title");
        const categoryCount = document.querySelector("[data-category-products-count]");
        const categoryStatus = document.querySelector("[data-category-products-status]");
        const categoryList = document.querySelector("[data-category-product-list]");
        const categorySearch = document.querySelector("[data-category-search]");
        let categoryRequest = null;
        let categoryItems = [];
        const renderCategoryItems = () => {
            if (!categoryList || !categoryStatus) return;
            const term = normalizeSearch(categorySearch?.value.trim() || "");
            const visible = categoryItems.filter((item) => normalizeSearch(
                item.name + " " + item.code
            ).includes(term));
            categoryList.replaceChildren();
            if (!visible.length) {
                const empty = document.createElement("p");
                empty.className = "category-search-empty";
                empty.textContent = categoryItems.length
                    ? "No hay productos que coincidan con la búsqueda."
                    : "Esta categoría todavía no tiene productos.";
                categoryList.append(empty);
                return;
            }
            visible.forEach((item) => {
                const link = document.createElement("a");
                link.className = "category-product-item";
                link.href = "/inventory/catalog/" + encodeURIComponent(item.id);
                const main = document.createElement("span");
                main.className = "category-product-item__main";
                const name = document.createElement("strong");
                name.textContent = item.name;
                const code = document.createElement("small");
                code.textContent = item.code;
                main.append(name, code);
                const stock = document.createElement("span");
                stock.className = "category-product-item__stock";
                stock.textContent = item.stock + " " + item.unit;
                const state = document.createElement("span");
                state.className = item.active ? "state-pill state-pill--active" : "state-pill state-pill--inactive";
                state.textContent = item.active ? "Activo" : "Inactivo";
                link.append(main, stock, state);
                categoryList.append(link);
            });
        };
        const loadCategoryProducts = async (trigger) => {
            if (!categoryDialog || !categoryList || !categoryStatus) return;
            categoryRequest?.abort();
            categoryRequest = new AbortController();
            const categoryId = trigger.dataset.categoryId || "";
            categoryItems = [];
            if (categoryTitle) categoryTitle.textContent = trigger.dataset.categoryName || "Productos de la categoría";
            if (categoryCount) categoryCount.textContent = (trigger.dataset.categoryCount || "0") + " productos asociados";
            if (categorySearch) { categorySearch.value = ""; categorySearch.disabled = true; }
            categoryList.replaceChildren();
            categoryStatus.hidden = false;
            categoryStatus.textContent = "Cargando productos…";
            try {
                const response = await fetch("/inventory/categories/" + encodeURIComponent(categoryId) + "/products", {
                    headers: {"Accept": "application/json"},
                    cache: "no-store",
                    credentials: "same-origin",
                    signal: categoryRequest.signal
                });
                const payload = await response.json();
                if (!response.ok) throw new Error(payload.error || "No fue posible consultar esta categoría.");
                if (!Array.isArray(payload.products)) throw new Error("La respuesta del servidor no es válida.");
                categoryItems = payload.products;
                if (categoryCount) categoryCount.textContent = payload.count + " productos asociados";
                categoryStatus.hidden = true;
                if (categorySearch) categorySearch.disabled = false;
                renderCategoryItems();
            } catch (error) {
                if (error.name === "AbortError") return;
                categoryStatus.textContent = error.message || "No se pudieron cargar los productos. Inténtalo de nuevo.";
                categoryList.replaceChildren();
            }
        };
        document.addEventListener("click", (event) => {
            if (!(event.target instanceof Element)) return;
            const trigger = event.target.closest("[data-category-browse]");
            if (trigger) loadCategoryProducts(trigger);
        }, {signal});
        categorySearch?.addEventListener("input", renderCategoryItems, {signal});
        categoryDialog?.addEventListener("close", () => {
            categoryRequest?.abort();
            if (categorySearch) categorySearch.value = "";
        }, {signal});
        const editForm = document.getElementById("edit-product-form");
        const editFields = {
            name: document.getElementById("edit-product-name"),
            sku: document.getElementById("edit-product-sku"),
            barcode: document.getElementById("edit-product-barcode"),
            category: document.getElementById("edit-product-category"),
            unit: document.getElementById("edit-product-unit"),
            minimum: document.getElementById("edit-product-minimum"),
            description: document.getElementById("edit-product-description"),
            maximum: document.getElementById("edit-product-maximum"),
            reorder: document.getElementById("edit-product-reorder"),
            trackLots: document.getElementById("edit-product-track-lots"),
            subtitle: document.getElementById("edit-product-subtitle")
        };
        const prepareProductEditor = (trigger) => {
            if (!editForm || !(trigger instanceof HTMLElement)) return;
            const product = trigger.dataset;
            editForm.action = "/inventory/catalog/" + encodeURIComponent(product.productId || "") + "/edit";
            editFields.name.value = product.productName || "";
            editFields.sku.value = product.productSku || "";
            editFields.barcode.value = product.productBarcode || "";
            editFields.category.value = product.productCategory || "";
            editFields.unit.value = product.productUnit || "";
            editFields.minimum.value = product.productMinimum || "0";
            if (editFields.description) editFields.description.value = product.productDescription || "";
            if (editFields.maximum) editFields.maximum.value = product.productMaximum || "";
            if (editFields.reorder) editFields.reorder.value = product.productReorder || product.productMinimum || "0";
            if (editFields.trackLots) editFields.trackLots.checked = product.productTrackLots === "true";
            editFields.subtitle.textContent = product.productName || "";
        };
        document.addEventListener("click", (event) => {
            if (!(event.target instanceof Element)) return;
            const trigger = event.target.closest("[data-product-edit]");
            if (trigger) prepareProductEditor(trigger);
        }, {signal});
        const requestedEditId = new URLSearchParams(window.location.search).get("edit_product");
        if (requestedEditId) {
            const requestedTrigger = Array.from(document.querySelectorAll("[data-product-edit]"))
                .find((trigger) => trigger.dataset.productId === requestedEditId);
            if (requestedTrigger) prepareProductEditor(requestedTrigger);
        }

        const menuPanels = new WeakMap();
        document.querySelectorAll("[data-context-menu]").forEach((menu, index) => {
            const panel = menu.querySelector(".context-menu");
            if (!panel) return;
            panel.id = panel.id || "inventory-context-menu-" + (index + 1);
            const trigger = menu.querySelector("[data-context-trigger]");
            if (trigger) trigger.setAttribute("aria-controls", panel.id);
            panel.addEventListener("keydown", (event) => {
                if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
                const items = Array.from(panel.querySelectorAll("[role='menuitem']:not([disabled])"));
                if (!items.length) return;
                event.preventDefault();
                const current = items.indexOf(document.activeElement);
                const next = event.key === "Home" ? 0
                    : event.key === "End" ? items.length - 1
                    : event.key === "ArrowDown" ? (current + 1) % items.length
                    : (current - 1 + items.length) % items.length;
                items[next].focus();
            }, {signal});
            menuPanels.set(menu, panel);
        });

        const closeMenus = (except = null) => {
            document.querySelectorAll("[data-context-menu]").forEach((menu) => {
                if (menu === except) return;
                const panel = menuPanels.get(menu);
                const trigger = menu.querySelector("[data-context-trigger]");
                if (panel) panel.hidden = true;
                if (trigger) trigger.setAttribute("aria-expanded", "false");
            });
        };
        document.addEventListener("click", (event) => {
            if (!(event.target instanceof Element)) return;
            const trigger = event.target.closest("[data-context-trigger]");
            if (trigger) {
                const menu = trigger.closest("[data-context-menu]");
                const panel = menu && menuPanels.get(menu);
                if (!panel) return;
                const opening = panel.hidden;
                closeMenus(menu);
                panel.hidden = !opening;
                trigger.setAttribute("aria-expanded", String(opening));
                if (opening) {
                    if (panel.parentElement !== document.body) document.body.append(panel);
                    const rect = trigger.getBoundingClientRect();
                    const width = 224;
                    const height = panel.getBoundingClientRect().height || 110;
                    const left = Math.max(8, Math.min(window.innerWidth - width - 8, rect.right - width));
                    const top = rect.bottom + height + 8 > window.innerHeight
                        ? Math.max(8, rect.top - height - 8)
                        : rect.bottom + 8;
                    panel.style.left = left + "px";
                    panel.style.top = top + "px";
                    const firstItem = panel.querySelector("[role='menuitem']");
                    if (firstItem instanceof HTMLElement) firstItem.focus();
                }
                return;
            }
            if (event.target.closest("[data-modal-open]")) { closeMenus(); return; }
            if (!event.target.closest("[data-context-menu]")) closeMenus();
        }, {signal});
        window.addEventListener("resize", () => closeMenus(), {signal});
        document.addEventListener("scroll", () => closeMenus(), {capture: true, signal});
        document.addEventListener("keydown", (event) => {
            if (event.key !== "Escape") return;
            const openTrigger = document.querySelector(
                "[data-context-trigger][aria-expanded='true']"
            );
            closeMenus();
            if (openTrigger instanceof HTMLElement) openTrigger.focus();
        }, {signal});

        document.querySelectorAll("[data-category-search]").forEach((input) => {
            input.addEventListener("input", () => {
                const id = input.dataset.categorySearch;
                const term = normalizeSearch(input.value.trim());
                const rows = document.querySelectorAll('[data-category-product-row="' + id + '"]');
                let visible = 0;
                rows.forEach((row) => {
                    const match = normalizeSearch(row.dataset.searchText || "").includes(term);
                    row.hidden = !match;
                    if (match) visible += 1;
                });
                const empty = document.querySelector('[data-category-search-empty="' + id + '"]');
                if (empty) empty.hidden = visible !== 0 || rows.length === 0;
            }, {signal});
        });
        document.querySelectorAll(".category-products-modal").forEach((dialog) => {
            dialog.addEventListener("close", () => {
                const search = dialog.querySelector("[data-category-search]");
                if (search) { search.value = ""; search.dispatchEvent(new Event("input")); }
            }, {signal});
        });
    };

    initialize();
    document.addEventListener("tawar:region-before-refresh", (event) => {
        if (event.detail?.id !== "inventory-live-region") return;
        const openTrigger = document.querySelector(
            "[data-context-trigger][aria-expanded='true']"
        );
        document.querySelectorAll(".context-menu").forEach((panel) => {
            if (panel.parentElement === document.body) panel.remove();
            else panel.hidden = true;
        });
        document.querySelectorAll("[data-context-trigger]").forEach((trigger) => {
            trigger.setAttribute("aria-expanded", "false");
        });
        if (openTrigger instanceof HTMLElement) openTrigger.blur();
    });
    document.addEventListener("tawar:region-refreshed", (event) => {
        if (event.detail?.id === "inventory-live-region") initialize();
    });
})();

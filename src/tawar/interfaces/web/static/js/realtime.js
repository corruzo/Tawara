"use strict";

(() => {
    const status = document.querySelector("[data-live-status]");
    if (!status) return;

    const statusLabel = status.querySelector("[data-live-status-label]");
    const setStatus = (state, label) => {
        status.dataset.liveState = state;
        if (statusLabel) statusLabel.textContent = label;
    };

    if (!window.EventSource) {
        setStatus("unavailable", "En vivo no disponible");
        return;
    }

    const showToast = (message, type = "info") => {
        if (window.TawarUI?.toast) {
            window.TawarUI.toast(message, {type, duration: 6500});
        }
    };

    const deferRefresh = (region, refresh) => {
        if (region.dataset.liveRefreshPending === "true") return;
        region.dataset.liveRefreshPending = "true";

        const run = () => {
            delete region.dataset.liveRefreshPending;
            refresh();
        };
        const openDialog = region.querySelector("dialog[open]");
        if (openDialog) {
            openDialog.addEventListener("close", run, {once: true});
            return;
        }

        const onFocusOut = (event) => {
            if (event.relatedTarget instanceof Node && region.contains(event.relatedTarget)) return;
            region.removeEventListener("focusout", onFocusOut);
            run();
        };
        region.addEventListener("focusout", onFocusOut);
    };

    const refreshRegion = async (id) => {
        const currentRegion = document.getElementById(id);
        if (!currentRegion) return;

        const refresh = () => refreshRegion(id);
        if (currentRegion.querySelector("dialog[open]")) {
            deferRefresh(currentRegion, refresh);
            return;
        }
        const focusedElement = document.activeElement;
        const isEditingField = focusedElement instanceof HTMLTextAreaElement
            || (focusedElement instanceof HTMLInputElement
                && !["button", "submit", "reset", "checkbox", "radio", "file", "hidden", "range", "color"]
                    .includes(focusedElement.type))
            || (focusedElement instanceof HTMLElement && focusedElement.isContentEditable);
        if (isEditingField && currentRegion.contains(focusedElement)) {
            deferRefresh(currentRegion, refresh);
            return;
        }

        const currentUrl = new URL(window.location.href);
        currentUrl.hash = "";
        currentUrl.searchParams.delete("toast");
        currentUrl.searchParams.delete("error");
        let response;
        let markup;
        try {
            response = await fetch(currentUrl.pathname + currentUrl.search, {
                method: "GET",
                headers: {
                    "Accept": "text/html",
                    "X-Tawar-Live": "true"
                },
                credentials: "same-origin",
                cache: "no-store"
            });
            if (response.ok) markup = await response.text();
        } catch {
            showToast("No se pudo conectar para actualizar esta sección.", "danger");
            return;
        }
        if (!response.ok) {
            showToast("El servidor no pudo actualizar esta sección.", "danger");
            return;
        }

        const parsed = new DOMParser().parseFromString(markup, "text/html");
        const replacement = parsed.getElementById(id);
        const liveRegion = document.getElementById(id);
        if (!replacement || !liveRegion) {
            showToast("La respuesta del servidor no contiene la sección esperada.", "danger");
            return;
        }
        const activeInventoryTab = id === "inventory-live-region"
            ? liveRegion.querySelector("[data-inventory-tab].is-active")?.dataset.inventoryTab
            : null;
        document.dispatchEvent(new CustomEvent("tawar:region-before-refresh", {detail: {id}}));
        liveRegion.replaceWith(document.importNode(replacement, true));
        document.dispatchEvent(new CustomEvent("tawar:region-refreshed", {detail: {id}}));
        if (activeInventoryTab) {
            document.querySelector('[data-inventory-tab="' + activeInventoryTab + '"]')?.click();
        }
    };

    const refreshCurrentPage = (topics) => {
        const path = window.location.pathname;
        if (path === "/admin/users" && topics.has("users")) {
            void refreshRegion("users-live-region");
        } else if (path === "/admin/audit" && topics.has("audit")) {
            void refreshRegion("audit-live-region");
        } else if (path === "/inventory/catalog" && topics.has("inventory")) {
            void refreshRegion("inventory-live-region");
        }
    };

    const source = new EventSource("/events");
    let disconnected = false;
    let pendingTopics = new Set();
    let notificationTimer = 0;

    const queueChange = (topic) => {
        pendingTopics.add(topic);
        if (notificationTimer) return;
        notificationTimer = window.setTimeout(() => {
            const changedTopics = pendingTopics;
            pendingTopics = new Set();
            notificationTimer = 0;
            refreshCurrentPage(changedTopics);
            const message = window.location.pathname === "/admin/audit" && changedTopics.has("audit")
                ? "El historial de actividad se actualizó."
                : window.location.pathname === "/admin/users" && changedTopics.has("users")
                    ? "El personal se actualizó desde otro dispositivo."
                    : window.location.pathname === "/inventory/catalog" && changedTopics.has("inventory")
                        ? "El inventario se actualizó desde otro dispositivo."
                        : "";
            if (message) showToast(message);
        }, 180);
    };

    source.onopen = () => {
        setStatus("connected", "En vivo");
        if (disconnected) {
            showToast("Conexión en vivo restablecida.");
            disconnected = false;
        }
    };
    source.onerror = () => {
        setStatus("reconnecting", "Reconectando…");
        disconnected = true;
    };

    source.addEventListener("live.connected", () => {
        setStatus("connected", "En vivo");
        refreshCurrentPage(new Set(["audit", "users", "inventory"]));
    });
    source.addEventListener("live.reset", () => {
        refreshCurrentPage(new Set(["audit", "users", "inventory"]));
    });
    source.addEventListener("audit.changed", () => queueChange("audit"));
    source.addEventListener("users.changed", () => queueChange("users"));
    source.addEventListener("inventory.changed", () => queueChange("inventory"));
    source.addEventListener("session.locked", () => {
        source.close();
        window.location.replace("/locked");
    });
    source.addEventListener("session.expired", () => {
        source.close();
        window.location.replace("/login");
    });
    source.addEventListener("permissions.changed", () => {
        source.close();
        window.location.replace("/");
    });

    window.addEventListener("pagehide", () => source.close(), {once: true});
})();

"use strict";

(() => {
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    if (csrfMeta) {
        document.body.addEventListener("htmx:configRequest", (event) => {
            event.detail.headers["X-CSRF-Token"] = csrfMeta.content;
        });
    }

    const toastMessages = {
        "profile-saved": ["Perfil actualizado", "success"],
        "secret-updated": ["Clave actualizada. Inicia sesión nuevamente.", "success"],
        "user-created": ["Usuario creado correctamente", "success"],
        "user-updated": ["Datos del usuario actualizados", "success"],
        "role-updated": ["Rol actualizado", "success"],
        "user-status-updated": ["Estado de acceso actualizado", "success"],
        "secret-reset": ["Clave restablecida. Se cerraron sus sesiones.", "success"],
        "user-unlocked": ["Acceso desbloqueado", "success"]
    };

    const showToast = (message, type = "success") => {
        if (window.TawarUI?.toast) {
            window.TawarUI.toast(message, {
                type: type === "error" ? "danger" : type,
                duration: 6500
            });
        }
    };

    const params = new URLSearchParams(window.location.search);
    const toastCode = params.get("toast");
    if (toastCode && toastMessages[toastCode]) {
        const [message, type] = toastMessages[toastCode];
        showToast(message, type);
        params.delete("toast");
        const cleanQuery = params.toString();
        window.history.replaceState({}, "", window.location.pathname + (cleanQuery ? "?" + cleanQuery : "") + window.location.hash);
    }

    document.querySelectorAll("[data-profile-toggle]").forEach((trigger) => {
        const menu = trigger.closest("[data-profile-menu]");
        const dropdown = menu && menu.querySelector(".profile-dropdown");
        if (!dropdown) return;
        const closeMenu = () => {
            dropdown.hidden = true;
            trigger.setAttribute("aria-expanded", "false");
            menu.classList.remove("is-open");
        };
        trigger.addEventListener("click", () => {
            const open = dropdown.hidden;
            dropdown.hidden = !open;
            trigger.setAttribute("aria-expanded", String(open));
            menu.classList.toggle("is-open", open);
        });
        document.addEventListener("click", (event) => {
            if (!menu.contains(event.target)) closeMenu();
        });
        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeMenu();
        });
    });

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) return;
        const trigger = event.target.closest("[data-modal-open]");
        if (trigger) {
            const modal = document.getElementById(trigger.dataset.modalOpen);
            if (modal && !modal.open && typeof modal.showModal === "function") modal.showModal();
            const menu = trigger.closest("[data-profile-menu]");
            const dropdown = menu && menu.querySelector(".profile-dropdown");
            const menuTrigger = menu && menu.querySelector("[data-profile-toggle]");
            if (dropdown) dropdown.hidden = true;
            if (menuTrigger) menuTrigger.setAttribute("aria-expanded", "false");
            if (menu) menu.classList.remove("is-open");
        }

        const closeButton = event.target.closest("[data-modal-close]");
        const modal = closeButton
            ? closeButton.closest("dialog")
            : event.target.matches("dialog.app-modal")
                ? event.target
                : null;
        if (modal?.open) modal.close();

        const passwordToggle = event.target.closest("[data-password-toggle]");
        if (passwordToggle) {
            const input = document.getElementById(passwordToggle.dataset.passwordToggle);
            if (!input) return;
            const visible = input.type === "text";
            input.type = visible ? "password" : "text";
            passwordToggle.textContent = visible ? "Mostrar" : "Ocultar";
            passwordToggle.setAttribute("aria-label", visible ? "Mostrar contraseña" : "Ocultar contraseña");
        }
    });

    document.querySelectorAll(".app-modal").forEach((modal) => {
        if (modal.hasAttribute("data-modal-autopen") && typeof modal.showModal === "function") {
            modal.showModal();
            const params = new URLSearchParams(window.location.search);
            params.delete("modal");
            params.delete("account_error");
            const query = params.toString();
            window.history.replaceState(
                {},
                "",
                window.location.pathname + (query ? "?" + query : "") + window.location.hash
            );
        }
    });

    document.addEventListener("submit", (event) => {
        const form = event.target;
        if (
            form instanceof HTMLFormElement
            && form.hasAttribute("data-confirm")
            && !window.confirm(form.dataset.confirm || "")
        ) {
            event.preventDefault();
        }
    });

    document.body.addEventListener("htmx:responseError", (event) => {
        const xhr = event.detail.xhr;
        if (!xhr || xhr.getResponseHeader("HX-CSRF-Error") !== "true") return;
        const errorBox = document.getElementById("csrf-error");
        if (errorBox) {
            errorBox.textContent = "Solicitud inválida o vencida. Recargue la página e intente de nuevo.";
            errorBox.hidden = false;
        }
        showToast("La sesión de seguridad venció. Recarga la página.", "error");
    });
})();

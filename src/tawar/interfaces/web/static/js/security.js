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

    const toastContainer = document.getElementById("toast-container");
    const showToast = (message, type = "success") => {
        if (!toastContainer) return;
        const toast = document.createElement("div");
        toast.className = "app-toast app-toast--" + type;
        toast.setAttribute("role", "status");
        const icon = document.createElement("span");
        icon.className = "toast-icon";
        icon.setAttribute("aria-hidden", "true");
        icon.textContent = type === "success" ? "✓" : "!";
        const text = document.createElement("span");
        text.textContent = message;
        const close = document.createElement("button");
        close.type = "button";
        close.className = "toast-close";
        close.setAttribute("aria-label", "Cerrar notificación");
        close.textContent = "×";
        close.addEventListener("click", () => toast.remove());
        toast.append(icon, text, close);
        toastContainer.append(toast);
        window.setTimeout(() => {
            toast.classList.add("is-leaving");
            window.setTimeout(() => toast.remove(), 220);
        }, 3800);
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

    document.querySelectorAll("[data-modal-open]").forEach((trigger) => {
        trigger.addEventListener("click", () => {
            const modal = document.getElementById(trigger.dataset.modalOpen);
            if (modal && typeof modal.showModal === "function") modal.showModal();
        });
    });

    document.querySelectorAll(".app-modal").forEach((modal) => {
        modal.querySelectorAll("[data-modal-close]").forEach((button) => {
            button.addEventListener("click", () => modal.close());
        });
        modal.addEventListener("click", (event) => {
            if (event.target === modal) modal.close();
        });
    });

    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirm)) event.preventDefault();
        });
    });

    document.querySelectorAll("[data-password-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
            const input = document.getElementById(button.dataset.passwordToggle);
            if (!input) return;
            const visible = input.type === "text";
            input.type = visible ? "password" : "text";
            button.textContent = visible ? "Mostrar" : "Ocultar";
            button.setAttribute("aria-label", visible ? "Mostrar contraseña" : "Ocultar contraseña");
        });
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

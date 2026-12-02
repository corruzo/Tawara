"use strict";

(() => {
    const toast = (message, {type = "info", duration = 6500} = {}) => {
        const host = document.getElementById("toast-container") || document.body;
        const item = document.createElement("div");
        item.className = "ui-toast ui-alert--" + type;
        item.setAttribute("role", type === "danger" ? "alert" : "status");

        const text = document.createElement("span");
        text.className = "ui-toast__message";
        text.textContent = message;

        const close = document.createElement("button");
        close.className = "ui-toast__close";
        close.type = "button";
        close.setAttribute("aria-label", "Cerrar aviso");
        close.textContent = "×";
        close.addEventListener("click", () => item.remove());

        item.append(text, close);
        host.append(item);
        if (duration > 0) window.setTimeout(() => item.remove(), duration);
    };

    const consumeFlashMessages = () => {
        document.querySelectorAll("[data-toast-message]").forEach((messageNode) => {
            const message = (messageNode.textContent || "").replace(/\\s+/g, " ").trim();
            if (message) toast(message, {type: "success", duration: 4800});
            messageNode.remove();
        });
    };

    window.TawarUI = Object.freeze({toast});

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", consumeFlashMessages, {once: true});
    } else {
        consumeFlashMessages();
    }
})();

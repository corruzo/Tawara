"use strict";

(() => {
    const toast = (message, {type = "info", duration = 6500} = {}) => {
        const host = document.getElementById("toast-container") || document.body;
        const cleanMessage = String(message || "").replace(/\s+/g, " ").trim();
        if (!cleanMessage) return;

        const safeType = ["info", "success", "warning", "danger"].includes(type) ? type : "info";
        const duplicate = [...host.querySelectorAll(".ui-toast")]
            .find((item) => item.dataset.toastMessage === cleanMessage && item.dataset.toastType === safeType);
        if (duplicate) duplicate.remove();

        const item = document.createElement("div");
        item.className = "ui-toast ui-alert--" + safeType;
        item.dataset.toastMessage = cleanMessage;
        item.dataset.toastType = safeType;
        item.setAttribute("role", safeType === "danger" || safeType === "warning" ? "alert" : "status");

        const text = document.createElement("span");
        text.className = "ui-toast__message";
        text.textContent = cleanMessage;

        const close = document.createElement("button");
        close.className = "ui-toast__close";
        close.type = "button";
        close.setAttribute("aria-label", "Cerrar aviso");
        close.textContent = "×";
        close.addEventListener("click", () => item.remove());

        item.append(text, close);
        host.append(item);

        while (host.querySelectorAll(".ui-toast").length > 4) {
            host.querySelector(".ui-toast")?.remove();
        }

        const timeout = Number.isFinite(Number(duration)) ? Math.max(0, Number(duration)) : 6500;
        if (timeout > 0) window.setTimeout(() => item.remove(), timeout);
    };

    const consumeFlashMessages = () => {
        document.querySelectorAll("[data-toast-message]").forEach((messageNode) => {
            const message = (messageNode.textContent || "").replace(/\s+/g, " ").trim();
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

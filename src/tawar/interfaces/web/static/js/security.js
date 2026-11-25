"use strict";

(() => {
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    if (csrfMeta) {
        document.body.addEventListener("htmx:configRequest", (event) => {
            event.detail.headers["X-CSRF-Token"] = csrfMeta.content;
        });
    }

    document.body.addEventListener("htmx:responseError", (event) => {
        const xhr = event.detail.xhr;
        if (!xhr || xhr.getResponseHeader("HX-CSRF-Error") !== "true") {
            return;
        }

        const errorBox = document.getElementById("csrf-error");
        if (errorBox) {
            errorBox.textContent = "Solicitud inválida o vencida. Recargue la página e intente de nuevo.";
            errorBox.hidden = false;
        }
    });

    const pinForm = document.getElementById("pin-form");
    if (!pinForm) {
        return;
    }

    const userIdInput = document.getElementById("form-user-id");
    const pinInput = document.getElementById("form-pin");
    const display = document.getElementById("pin-display");
    const selectedName = document.getElementById("selected-user-name");
    const pinPanel = document.getElementById("pin-pad-container");
    let currentPin = "";

    const updateDisplay = () => {
        display.textContent = "•".repeat(currentPin.length);
        pinInput.value = currentPin;
    };

    document.querySelectorAll(".staff-card").forEach((button) => {
        button.addEventListener("click", () => {
            userIdInput.value = button.dataset.userId;
            selectedName.textContent = `PIN de ${button.dataset.username}`;
            pinPanel.hidden = false;
            currentPin = "";
            updateDisplay();
        });
    });

    document.querySelectorAll(".pin-key").forEach((button) => {
        button.addEventListener("click", () => {
            if (button.dataset.pinAction === "digit" && /^\d$/.test(button.dataset.pinDigit || "")) {
                if (currentPin.length < 6) {
                    currentPin += button.dataset.pinDigit;
                }
            } else if (button.dataset.pinAction === "clear") {
                currentPin = "";
            } else if (button.dataset.pinAction === "backspace") {
                currentPin = currentPin.slice(0, -1);
            }
            updateDisplay();
        });
    });
})();

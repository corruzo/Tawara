"use strict";

(() => {
    const credentialRules = {
        cashier: {
            inputMode: "numeric",
            pattern: "[0-9]{4,6}",
            min: 4,
            max: 6,
            help: "PIN de cajero: 4 a 6 dígitos. Evita números repetidos o consecutivos."
        },
        supervisor: {
            inputMode: "numeric",
            pattern: "[0-9]{6}",
            min: 6,
            max: 6,
            help: "PIN de supervisor: exactamente 6 dígitos. Evita números repetidos o consecutivos."
        },
        owner: {
            inputMode: "text",
            pattern: "",
            min: 10,
            max: 512,
            help: "Contraseña de propietario: mínimo 10 caracteres."
        }
    };

    const configureSecretField = (form, role) => {
        if (!form) return;
        const input = form.querySelector("[data-role-secret-input]");
        const help = form.querySelector("[data-role-secret-help]");
        const rule = credentialRules[role] || credentialRules.cashier;
        if (input) {
            input.inputMode = rule.inputMode;
            input.minLength = rule.min;
            input.maxLength = rule.max;
            if (rule.pattern) input.pattern = rule.pattern;
            else input.removeAttribute("pattern");
            input.setCustomValidity("");
        }
        if (help) help.textContent = rule.help;
    };

    const createForm = document.querySelector("#create-user-modal form");
    if (createForm) {
        const roleInputs = createForm.querySelectorAll('input[name="role"]');
        const updateCreateRule = () => {
            const selected = createForm.querySelector('input[name="role"]:checked');
            configureSecretField(createForm, selected?.value || "cashier");
        };
        roleInputs.forEach((radio) => radio.addEventListener("change", updateCreateRule));
        updateCreateRule();
    }

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) return;

        const editTrigger = event.target.closest("[data-user-edit]");
        if (editTrigger) {
            const id = editTrigger.dataset.userId || "";
            const form = document.querySelector("[data-user-edit-form]");
            if (form) {
                form.action = "/admin/users/" + encodeURIComponent(id) + "/update";
                const name = form.querySelector("#edit-user-display-name");
                const username = form.querySelector("[data-user-edit-username]");
                if (name) name.value = editTrigger.dataset.userName || "";
                if (username) username.textContent = "@" + (editTrigger.dataset.userUsername || "");
                form.querySelectorAll('input[name="role"]').forEach((radio) => {
                    radio.checked = radio.value === editTrigger.dataset.userRole;
                });
            }
            return;
        }

        const resetTrigger = event.target.closest("[data-user-reset]");
        if (resetTrigger) {
            const id = resetTrigger.dataset.userId || "";
            const form = document.querySelector("[data-user-reset-form]");
            if (form) {
                form.action = "/admin/users/" + encodeURIComponent(id) + "/reset-secret";
                const name = form.querySelector("[data-user-reset-name]");
                const secret = form.querySelector("#reset-user-secret");
                if (name) name.textContent = resetTrigger.dataset.userName || "este usuario";
                if (secret) secret.value = "";
                configureSecretField(form, resetTrigger.dataset.userRole || "cashier");
            }
        }
    }, {capture: true});
})();

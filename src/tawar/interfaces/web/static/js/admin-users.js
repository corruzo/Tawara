"use strict";

(() => {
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
            }
        }
    }, {capture: true});
})();

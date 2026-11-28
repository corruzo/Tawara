"use strict";
/* Lightweight delegated behavior for shared UI; no framework, observers or dependencies. */
(() => {
  const closeMenus = (except = null) => document.querySelectorAll("[data-ui-menu]").forEach(menu => {
    if (menu === except) return;
    menu.hidden = true;
    const trigger = document.querySelector('[aria-controls="' + menu.id + '"]');
    if (trigger) trigger.setAttribute("aria-expanded","false");
  });
  document.addEventListener("click", event => {
    const target = event.target.closest("[data-dialog-open]");
    if (target) {
      const dialog = document.getElementById(target.dataset.dialogOpen);
      if (dialog?.showModal) dialog.showModal();
    }
    const closeDialog = event.target.closest("[data-dialog-close]");
    if (closeDialog) closeDialog.closest("dialog")?.close();
    const menuToggle = event.target.closest("[data-ui-menu-toggle]");
    if (menuToggle) {
      const menu = document.getElementById(menuToggle.dataset.uiMenuToggle);
      if (!menu) return;
      const open = menu.hidden;
      closeMenus(menu);
      menu.hidden = !open;
      menuToggle.setAttribute("aria-expanded",String(open));
    } else if (event.target.closest("[data-ui-menu-item]")) closeMenus();\n    else if (!event.target.closest("[data-ui-menu]")) closeMenus();
    const popToggle = event.target.closest("[data-ui-popover-toggle]");
    if (popToggle) {
      const panel = document.getElementById(popToggle.dataset.uiPopoverToggle);
      if (panel) panel.hidden = !panel.hidden;
    }
    const dismiss = event.target.closest("[data-ui-dismiss]");
    if (dismiss) dismiss.closest("[data-ui-dismissible]")?.remove();
    const switchButton = event.target.closest("[data-ui-switch]");
    if (switchButton) {
      const on = switchButton.getAttribute("aria-checked") !== "true";
      switchButton.setAttribute("aria-checked",String(on));
      const hiddenInput = switchButton.dataset.input && document.getElementById(switchButton.dataset.input);
      if (hiddenInput) { hiddenInput.value = on ? "1" : "0"; hiddenInput.dispatchEvent(new Event("change",{bubbles:true})); }
    }
  });
  document.addEventListener("contextmenu", event => {
    const host = event.target.closest("[data-ui-context]");
    if (!host) return;
    const menu = document.getElementById(host.dataset.uiContext);
    if (!menu) return;
    event.preventDefault();
    closeMenus(menu);
    menu.hidden = false;
    menu.style.position = "fixed";
    menu.style.left = Math.min(event.clientX,window.innerWidth - menu.offsetWidth - 8) + "px";
    menu.style.top = Math.min(event.clientY,window.innerHeight - menu.offsetHeight - 8) + "px";
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    closeMenus();
    document.querySelectorAll("[data-ui-popover-panel]").forEach(panel => panel.hidden = true);\n    document.querySelectorAll(".ui-popover[open]").forEach(popover => popover.open = false);
  });
  document.addEventListener("click", event => {
    if (!event.target.closest("[data-ui-popover-toggle]")) document.querySelectorAll("[data-ui-popover-panel]").forEach(panel => panel.hidden = true);\n    if (!event.target.closest(".ui-popover")) document.querySelectorAll(".ui-popover[open]").forEach(popover => popover.open = false);
  });
  const toast = (message,{type="info",duration=4200}={}) => {
    const host = document.getElementById("toast-container") || document.body;
    const item = document.createElement("div");
    item.className = "ui-toast ui-alert--" + type;
    item.setAttribute("role",type === "danger" ? "alert" : "status");
    const text = document.createElement("span");
    text.className = "ui-toast__message";
    text.textContent = message;
    const close = document.createElement("button");
    close.className = "ui-toast__close";
    close.type = "button";
    close.setAttribute("aria-label","Cerrar aviso");
    close.textContent = "×";
    close.addEventListener("click",() => item.remove());
    item.append(text,close);
    host.append(item);
    if (duration > 0) window.setTimeout(() => item.remove(),duration);
  };
  window.TawarUI = Object.freeze({toast});
})();

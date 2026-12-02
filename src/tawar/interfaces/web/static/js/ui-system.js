"use strict";

(() => {
    const mobileToggle = document.querySelector("[data-mobile-nav-toggle]");
    const sidebar = document.getElementById("primary-sidebar");
    const backdrop = document.querySelector("[data-mobile-nav-close]");

    if (!(mobileToggle instanceof HTMLButtonElement)
        || !(sidebar instanceof HTMLElement)
        || !(backdrop instanceof HTMLElement)) {
        return;
    }

    const closeNavigation = (restoreFocus = false) => {
        const wasOpen = document.body.classList.contains("mobile-nav-open");
        document.body.classList.remove("mobile-nav-open");
        mobileToggle.setAttribute("aria-expanded", "false");
        mobileToggle.setAttribute("aria-label", "Abrir menú");
        if (wasOpen && restoreFocus) mobileToggle.focus();
    };

    const openNavigation = () => {
        document.body.classList.add("mobile-nav-open");
        mobileToggle.setAttribute("aria-expanded", "true");
        mobileToggle.setAttribute("aria-label", "Cerrar menú");
        sidebar.querySelector(".sidebar-link")?.focus({preventScroll: true});
    };

    mobileToggle.addEventListener("click", () => {
        if (document.body.classList.contains("mobile-nav-open")) {
            closeNavigation();
        } else {
            openNavigation();
        }
    });

    backdrop.addEventListener("click", () => closeNavigation(true));

    sidebar.addEventListener("click", (event) => {
        if (event.target instanceof Element && event.target.closest("a")) {
            closeNavigation();
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeNavigation(true);
    });

    window.addEventListener("resize", () => {
        if (window.innerWidth > 720) closeNavigation();
    });
})();

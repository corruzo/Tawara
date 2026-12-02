"use strict";

(() => {
    const mobileToggle = document.querySelector("[data-mobile-nav-toggle]");
    const sidebar = document.getElementById("primary-sidebar");
    const backdrop = document.querySelector("[data-mobile-nav-close]");
    if (!(mobileToggle instanceof HTMLButtonElement)
        || !(sidebar instanceof HTMLElement)
        || !(backdrop instanceof HTMLElement)) return;

    const focusableSelector = [
        "a[href]", "button:not([disabled])", "input:not([disabled])",
        "select:not([disabled])", "textarea:not([disabled])", "[tabindex]:not([tabindex='-1'])"
    ].join(",");

    const closeNavigation = (restoreFocus = false) => {
        const wasOpen = document.body.classList.contains("mobile-nav-open");
        document.body.classList.remove("mobile-nav-open");
        mobileToggle.setAttribute("aria-expanded", "false");
        mobileToggle.setAttribute("aria-label", "Abrir menú");
        if (wasOpen && restoreFocus) mobileToggle.focus({preventScroll: true});
    };

    const openNavigation = () => {
        document.body.classList.add("mobile-nav-open");
        mobileToggle.setAttribute("aria-expanded", "true");
        mobileToggle.setAttribute("aria-label", "Cerrar menú");
        const firstLink = sidebar.querySelector(".sidebar-link");
        if (firstLink instanceof HTMLElement) firstLink.focus({preventScroll: true});
    };

    mobileToggle.addEventListener("click", () => {
        if (document.body.classList.contains("mobile-nav-open")) closeNavigation(true);
        else openNavigation();
    });
    backdrop.addEventListener("click", () => closeNavigation(true));

    sidebar.addEventListener("click", (event) => {
        if (event.target instanceof Element && event.target.closest("a")) closeNavigation();
    });

    document.addEventListener("keydown", (event) => {
        if (!document.body.classList.contains("mobile-nav-open")) return;
        if (event.key === "Escape") {
            event.preventDefault();
            closeNavigation(true);
            return;
        }
        if (event.key !== "Tab") return;
        const items = [...sidebar.querySelectorAll(focusableSelector)]
            .filter((item) => item instanceof HTMLElement && item.getClientRects().length > 0);
        if (!items.length) {
            event.preventDefault();
            mobileToggle.focus();
            return;
        }
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && (document.activeElement === first || document.activeElement === mobileToggle)) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });

    window.addEventListener("resize", () => {
        if (window.innerWidth > 720) closeNavigation();
    });
})();

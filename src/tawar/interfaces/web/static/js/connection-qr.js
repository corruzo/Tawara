"use strict";

(() => {
    const status = document.querySelector("[data-connection-status]");
    const panel = document.querySelector("[data-connection-panel]");
    const addressSelect = document.querySelector("[data-connection-address]");
    const qrImage = document.querySelector("[data-connection-qr]");
    const urlLink = document.querySelector("[data-connection-url]");
    const retryButton = document.querySelector("[data-connection-retry]");

    if (
        !(status instanceof HTMLElement)
        || !(panel instanceof HTMLElement)
        || !(addressSelect instanceof HTMLSelectElement)
        || !(qrImage instanceof HTMLImageElement)
        || !(urlLink instanceof HTMLAnchorElement)
        || !(retryButton instanceof HTMLButtonElement)
    ) return;

    const showSelectedAddress = () => {
        const selected = addressSelect.value;
        if (!selected) return;
        const qrUrl = new URL("/connect/qr.svg", window.location.origin);
        qrUrl.searchParams.set("address", selected);
        qrImage.src = qrUrl.toString();
        const option = addressSelect.selectedOptions[0];
        if (!option || !option.dataset.url) return;
        urlLink.href = option.dataset.url || "";
        urlLink.textContent = option.dataset.url || "";
        qrImage.hidden = false;
        urlLink.hidden = false;
    };

    const loadAddresses = async () => {
        status.textContent = "Detectando una dirección de red local…";
        retryButton.hidden = true;
        panel.hidden = true;
        addressSelect.disabled = true;
        qrImage.removeAttribute("src");
        qrImage.hidden = true;
        urlLink.removeAttribute("href");
        urlLink.hidden = true;
        try {
            const response = await fetch("/connect/addresses", {
                headers: { "Accept": "application/json" },
                cache: "no-store",
                credentials: "same-origin"
            });
            if (!response.ok) throw new Error("El servidor respondió con " + response.status + ".");
            const result = await response.json();
            if (typeof result.available !== "boolean" || typeof result.message !== "string") {
                throw new Error("La respuesta de detección no tiene un formato válido.");
            }
            status.textContent = result.message;
            if (!result.available) return;
            if (!Array.isArray(result.addresses) || result.addresses.length === 0) {
                throw new Error("El servidor no devolvió direcciones de red.");
            }
            addressSelect.replaceChildren();
            if (result.addresses.length > 1) {
                const placeholder = document.createElement("option");
                placeholder.value = "";
                placeholder.textContent = "Selecciona la dirección de tu red Wi-Fi";
                placeholder.disabled = true;
                placeholder.selected = true;
                addressSelect.append(placeholder);
            }
            result.addresses.forEach((entry) => {
                if (typeof entry.ip !== "string" || typeof entry.url !== "string") {
                    throw new Error("Una dirección recibida no tiene un formato válido.");
                }
                const phoneUrl = new URL(entry.url);
                if (
                    phoneUrl.protocol !== "http:"
                    || phoneUrl.hostname !== entry.ip
                    || phoneUrl.pathname !== "/login"
                ) {
                    throw new Error("El enlace recibido no corresponde a una dirección local válida.");
                }
                const option = document.createElement("option");
                option.value = entry.ip;
                option.textContent = entry.ip;
                option.dataset.url = phoneUrl.toString();
                addressSelect.append(option);
            });
            addressSelect.disabled = false;
            panel.hidden = false;
            if (result.addresses.length === 1) showSelectedAddress();
        } catch (error) {
            console.error("No se pudo preparar el acceso QR local.", error);
            status.textContent = "No se pudo detectar la dirección local. Comprueba el servidor e inténtalo de nuevo.";
            retryButton.hidden = false;
        }
    };

    document.addEventListener("click", (event) => {
        if (!(event.target instanceof Element)) return;
        if (event.target.closest('[data-modal-open="connection-modal"]')) loadAddresses();
        if (event.target.closest("[data-connection-retry]")) loadAddresses();
    });
    addressSelect.addEventListener("change", showSelectedAddress);
    qrImage.addEventListener("error", () => {
        status.textContent = "No se pudo generar el código QR para esta dirección.";
        retryButton.hidden = false;
    });
})();

"""Browser-level UI checks run by the dedicated Chromium workflow."""

import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from tawar.config import Config
from tawar.interfaces.web.app import create_app


def test_setup_catalog_personnel_audit_and_mobile(tmp_path: Path) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    config = Config(
        db_path=tmp_path / "browser.db",
        host="127.0.0.1",
        port=port,
        timezone="America/Caracas",
        idle_timeout_staff_seconds=180,
        idle_timeout_owner_seconds=600,
        log_dir=tmp_path / "logs",
        trusted_hosts=("127.0.0.1", "localhost"),
    )
    server_config = uvicorn.Config(create_app(config), host="127.0.0.1", port=port)
    server_config.log_level = "critical"
    server_config.access_log = False
    server = uvicorn.Server(server_config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert server.started, "Tawara server failed to start"
    base = f"http://127.0.0.1:{port}"
    artifacts = Path("ui-artifacts")
    artifacts.mkdir()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(10000)
            page.goto(base + "/setup")
            expect(page.get_by_role("heading", name="Configura tu negocio")).to_be_visible()
            page.screenshot(path=str(artifacts / "setup-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"setup": width, "dimensions": dimensions}
                if width == 360:
                    page.screenshot(path=str(artifacts / "setup-mobile-360.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_label("Nombre del establecimiento").fill("Comercio demo")
            page.get_by_label("Nombre y apellido").fill("Usuario propietario")
            page.get_by_label("Usuario de acceso").fill("dueno")
            page.locator("#password").fill("propietario-demo-2026")
            page.locator("#password-confirm").fill("propietario-demo-2026")
            page.get_by_role("button", name="Crear cuenta y comenzar").click()
            expect(page.get_by_role("heading", name="Inicio")).to_be_visible()
            page.screenshot(path=str(artifacts / "dashboard-desktop.png"), full_page=True)
            page.get_by_role("link", name="Catálogo", exact=True).click()
            page.get_by_role("tab", name="Categorías").click()
            page.locator("#new-category-name").fill("Bebidas")
            page.get_by_role("button", name="Crear categoría").click()
            page.get_by_role("tab", name="Productos").click()
            page.get_by_role("button", name="Nuevo producto").click()
            page.locator("#product-name").fill("Producto demo")
            page.locator("#product-sku").fill("DEMO-01")
            page.locator("#product-category").select_option(label="Bebidas")
            page.locator("#product-stock").fill("24")
            page.locator("#product-minimum").fill("6")
            page.get_by_role("button", name="Guardar producto").click()
            expect(page.get_by_text("Producto demo", exact=True).first).to_be_visible()
            page.screenshot(path=str(artifacts / "catalog-desktop.png"), full_page=True)
            page.get_by_role("link", name="Producto demo", exact=True).click()
            expect(page.get_by_role("heading", name="Producto demo")).to_be_visible()
            expect(page.get_by_text("Historial de movimientos")).to_be_visible()
            page.screenshot(path=str(artifacts / "product-detail-desktop.png"), full_page=True)
            page.goto(base + "/inventory/catalog")
            page.get_by_role("button", name="Más acciones para Producto demo").click()
            page.get_by_role("menuitem", name="Registrar movimiento").click()
            expect(page.locator("#movement-modal")).to_be_visible()
            page.locator("#movement-type").select_option("out")
            page.locator("#movement-quantity").fill("2")
            page.locator("#movement-reason").fill("Prueba visual de salida")
            page.get_by_role("button", name="Confirmar movimiento").click()
            expect(page.get_by_text("Producto demo", exact=True).first).to_be_visible()
            page.locator("[data-product-edit]").click()
            expect(page.locator("#edit-product-modal")).to_be_visible()
            page.locator("#edit-product-name").fill("Producto demo actualizado")
            page.get_by_role("button", name="Guardar cambios").click()
            expect(page.get_by_text("Producto demo actualizado", exact=True).first).to_be_visible()
            page.get_by_role("tab", name="Categorías").click()
            page.get_by_role("button", name="Ver productos").click()
            expect(page.locator("#category-products-modal")).to_be_visible()
            category_dialog = page.locator("#category-products-modal")
            expect(
                category_dialog.get_by_text("Producto demo actualizado", exact=True)
            ).to_be_visible()
            page.screenshot(path=str(artifacts / "category-browser-desktop.png"), full_page=True)
            page.get_by_role("button", name="Listo").click()
            page.get_by_role("link", name="Personal", exact=True).click()
            page.get_by_role("button", name="Nuevo usuario").click()
            page.locator("#new-display-name").fill("Cajero demo")
            page.locator("#new-username").fill("cajero")
            page.locator("#new-secret").fill("4826")
            page.get_by_role("button", name="Crear usuario").click()
            expect(page.get_by_text("Cajero demo", exact=True)).to_be_visible()
            page.get_by_role("button", name="Editar Cajero demo").click()
            page.locator("#edit-user-display-name").fill("Cajero actualizado")
            page.get_by_role("button", name="Guardar cambios").click()
            expect(page.get_by_text("Cajero actualizado", exact=True)).to_be_visible()
            page.get_by_role("button", name="Restablecer clave de Cajero actualizado").click()
            expect(page.locator("#reset-user-secret")).to_have_attribute("inputmode", "numeric")
            page.locator("#reset-user-secret").fill("7391")
            page.get_by_role("button", name="Restablecer acceso").click()
            expect(page.get_by_text("Cajero actualizado", exact=True)).to_be_visible()
            page.screenshot(path=str(artifacts / "personnel-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {
                    "personnel": width,
                    "dimensions": dimensions,
                }
                if width == 360:
                    row = page.locator(".user-table tbody tr").first
                    expect(row.locator('td[data-label="Persona"]')).to_be_visible()
                    expect(row.locator('td[data-label="Rol"]')).to_be_visible()
                    expect(row.locator('td[data-label="Estado de acceso"]')).to_be_visible()
                    expect(row.locator('td[data-label="Acciones"]')).to_be_visible()
                    page.screenshot(
                        path=str(artifacts / "personnel-mobile-360.png"), full_page=True
                    )
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("link", name="Auditoría", exact=True).click()
            page.get_by_role("button", name="Verificar integridad").click()
            expect(page.locator("#verify-result")).to_contain_text("Cadena de auditoría ÍNTEGRA")
            page.screenshot(path=str(artifacts / "audit-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"audit": width, "dimensions": dimensions}
                if width == 360:
                    expect(page.locator(".audit-scroll-hint")).to_be_visible()
                    page.screenshot(path=str(artifacts / "audit-mobile-360.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.locator("[data-profile-toggle]").click()
            expect(page.locator("#profile-dropdown")).to_be_visible()
            page.get_by_role("button", name="Mi cuenta").click()
            expect(page.locator("#account-modal")).to_be_visible()
            expect(page.locator("#account-new-secret")).to_have_attribute("minlength", "10")
            page.screenshot(path=str(artifacts / "account-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"account": width, "dimensions": dimensions}
                if width == 360:
                    page.screenshot(path=str(artifacts / "account-mobile-360.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.locator("#account-modal [data-modal-close]").click()
            page.goto(base + "/locked")
            expect(page.get_by_role("heading", name="Vuelve a tu sesión")).to_be_visible()
            expect(page.locator(".locked-identity")).to_contain_text("@dueno")
            page.screenshot(path=str(artifacts / "locked-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"locked": width, "dimensions": dimensions}
                if width == 360:
                    page.screenshot(path=str(artifacts / "locked-mobile-360.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="Cerrar sesión y cambiar de usuario").click()
            expect(page).to_have_url(base + "/login")
            page.screenshot(path=str(artifacts / "login-desktop.png"), full_page=True)
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"login": width, "dimensions": dimensions}
                if width == 360:
                    page.screenshot(path=str(artifacts / "login-mobile-360.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="Conectar desde mi teléfono").click()
            expect(page.locator("#connection-modal")).to_be_visible()
            page.locator("#connection-modal [data-modal-close]").last.click()
            page.locator("#username").fill("dueno")
            page.locator("#secret").fill("propietario-demo-2026")
            page.get_by_role("button", name="Ingresar").click()
            expect(page.get_by_role("heading", name="Inicio")).to_be_visible()
            page.locator("[data-profile-toggle]").click()
            expect(page.locator("[data-profile-toggle]")).to_have_attribute("aria-expanded", "true")
            page.locator(".profile-logout-form").evaluate("(form) => form.requestSubmit()")
            expect(page).to_have_url(base + "/login")
            page.locator("#username").fill("cajero")
            page.locator("#secret").fill("7391")
            page.get_by_role("button", name="Ingresar").click()
            page.goto(base + "/admin/users")
            expect(page.get_by_role("heading", name="Acceso Denegado")).to_be_visible()
            page.screenshot(path=str(artifacts / "permission-denied-desktop.png"), full_page=True)
            page.goto(base + "/inventory/catalog")
            for width in (360, 390, 768, 1024, 1366, 1920):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(250)
                if width <= 720:
                    expect(page.locator("#primary-sidebar")).to_be_hidden()
                else:
                    expect(page.locator("#primary-sidebar")).to_be_visible()
                dimensions = page.evaluate(
                    "() => [innerWidth, document.documentElement.scrollWidth]"
                )
                assert dimensions[1] <= dimensions[0], {"viewport": width, "dimensions": dimensions}
                if width == 360:
                    mobile_product = page.locator(".catalog-products-table tbody tr").first
                    expect(mobile_product.locator('td[data-label="Producto"]')).to_be_visible()
                    expect(mobile_product.locator('td[data-label="Existencia"]')).to_be_visible()
                    expect(mobile_product.locator('td[data-label="Estado"]')).to_be_visible()
                    expect(mobile_product.locator('td[data-label="Acciones"]')).to_be_visible()
                    table_dimensions = page.locator(".catalog-products-table").evaluate(
                        "(table) => [table.clientWidth, table.scrollWidth]"
                    )
                    assert table_dimensions[1] <= table_dimensions[0], table_dimensions
                    page.screenshot(path=str(artifacts / "catalog-mobile-360.png"), full_page=True)
                elif width == 768:
                    page.screenshot(path=str(artifacts / "catalog-tablet-768.png"), full_page=True)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)

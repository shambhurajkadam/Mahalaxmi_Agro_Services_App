"""Mahalaxmi Agro Services — app entry point."""

import reflex as rx

from .components.shell import FONT_STYLESHEET, SHOP_TITLE
from .pages.billing import billing_page
from .pages.catalog import catalog_page
from .pages.customers import customers_page
from .pages.dashboard import dashboard_page
from .pages.login import login_page
from .pages.product import product_page
from .pages.product_form import product_form_page
from .pages.inbox import inbox_page
from .pages.products import products_page
from .pages.settings import settings_page
from .pages.staff import staff_page
from .pages.stock import stock_page
from .state import AuthState, BillingState, CustomersState, CatalogState, DashboardState, ProductFormState, InboxState, ProductsState, ProductState, SettingsState, StaffState, StockState

DESCRIPTION = "Fertilizers, pesticides, seeds and farm supplies. Live prices and stock. | खते, औषधे, बियाणे व शेती साहित्य."

app = rx.App(
    stylesheets=[FONT_STYLESHEET, "/theme.css"],
    head_components=[
        rx.el.link(rel="icon", href="/favicon.svg", type="image/svg+xml"),
        rx.el.meta(name="theme-color", content="#a63a40"),
    ],
)

app.add_page(catalog_page, route="/", title=SHOP_TITLE, description=DESCRIPTION, on_load=CatalogState.load)
app.add_page(product_page, route="/product/[pid]", title=SHOP_TITLE, on_load=ProductState.load)
app.add_page(login_page, route="/login", title=f"Sign in | {SHOP_TITLE}", on_load=AuthState.login_page_load)
app.add_page(dashboard_page, route="/admin", title=f"Dashboard | {SHOP_TITLE}", on_load=DashboardState.load)
app.add_page(products_page, route="/admin/products", title=f"Products | {SHOP_TITLE}", on_load=ProductsState.load)
app.add_page(product_form_page, route="/admin/products/edit", title=f"Product | {SHOP_TITLE}", on_load=ProductFormState.load)
app.add_page(stock_page, route="/admin/stock", title=f"Stock | {SHOP_TITLE}", on_load=StockState.load)
app.add_page(inbox_page, route="/admin/inbox", title=f"Enquiries | {SHOP_TITLE}", on_load=InboxState.load)
app.add_page(staff_page, route="/admin/staff", title=f"Staff | {SHOP_TITLE}", on_load=StaffState.load)
app.add_page(settings_page, route="/admin/settings", title=f"Settings | {SHOP_TITLE}", on_load=SettingsState.load)
app.add_page(billing_page, route="/admin/billing", title=f"Billing | {SHOP_TITLE}", on_load=BillingState.load)
app.add_page(customers_page, route="/admin/customers", title=f"Customers | {SHOP_TITLE}", on_load=CustomersState.load)

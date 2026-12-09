"""Mahalaxmi Agro Services — app entry point."""

import reflex as rx

from . import config
from .components.shell import FONT_STYLESHEET, SHOP_TITLE
from .pages.billing import billing_page
from .pages.catalog import catalog_page
from .pages.customers import customers_page
from .pages.dashboard import dashboard_page
from .pages.find_shop import find_shop_page
from .pages.login import login_page
from .pages.product import product_page
from .pages.product_form import product_form_page
from .pages.gallery import gallery_page
from .pages.gallery_admin import gallery_admin_page
from .pages.inbox import inbox_page
from .pages.invoice_view import invoice_view_page
from .pages.invoices import invoices_page
from .pages.payments import payments_page
from .pages.products import products_page
from .pages.settings import settings_page
from .pages.staff import staff_page
from .pages.stock import stock_page
from .state.gallery import GalleryState
from .state.gallery_admin import GalleryAdminState
from .state.invoice_view import InvoiceViewState
from .state.invoice_settings import InvoiceSettingsState
from .state.whatsapp_settings import WhatsAppSettingsState
from .state.invoices import InvoicesState
from .state.payments import PaymentsState
from .state import AuthState, BillingState, CustomersState, CatalogState, DashboardState, ProductFormState, InboxState, ProductsState, ProductState, SettingsState, StaffState, StockState
from .state.shop_map import ShopMapState

DESCRIPTION = "Fertilizers, pesticides, seeds and farm supplies. Live prices and stock. | खते, औषधे, बियाणे व शेती साहित्य."
FIND_SHOP_DESCRIPTION = "Find Mahalaxmi Agro Services at Wathar Phata, Wathar Ni., Satara: map, directions and phone number. | दुकानाचा पत्ता, नकाशा व फोन नंबर."
PRODUCT_DESCRIPTION = "Price, stock and details of this product at Mahalaxmi Agro Services. | या उत्पादनाची किंमत, साठा व माहिती."
# One preview picture for every page (a full address is needed in link previews and search results).
OG_IMAGE = f"{config.PREVIEW_BASE}/og-image.jpg"
# Owner and sign-in pages: not for search results.
NOINDEX = [{"name": "robots", "content": "noindex, nofollow"}]
NOINDEX_LOGIN = [{"name": "robots", "content": "noindex"}]  # links stay followable; /login must stay crawlable to show this tag
HIDE_FROM_SITEMAP = {"sitemap": None}

app = rx.App(
    stylesheets=[FONT_STYLESHEET, "/theme.css"],
    head_components=[
        rx.el.link(rel="icon", href="/favicon.ico", sizes="any"),
        rx.el.link(rel="icon", href="/favicon-64.png", type="image/png", sizes="64x64"),
        rx.el.link(rel="apple-touch-icon", href="/apple-touch-icon.png"),
        rx.el.link(rel="manifest", href="/manifest.json"),
        rx.el.meta(name="theme-color", content="#a63a40"),
        rx.el.meta(property="og:type", content="website"),
        rx.el.meta(property="og:site_name", content="Mahalaxmi Agro Services"),
        rx.el.meta(property="og:image:width", content="1200"),
        rx.el.meta(property="og:image:height", content="630"),
        rx.el.meta(name="twitter:card", content="summary_large_image"),
        rx.el.meta(name="twitter:image", content=f"{config.PREVIEW_BASE}/og-image.jpg"),
        rx.el.script(src="/update.js", defer=True),  # "A new version is ready" (see appversion.py)
    ],
)

app.add_page(catalog_page, route="/", title=SHOP_TITLE, description=DESCRIPTION, image=OG_IMAGE, on_load=CatalogState.load,
             context={"sitemap": {"priority": 1.0, "changefreq": "daily"}})
app.add_page(product_page, route="/product/[pid]", title=SHOP_TITLE, description=PRODUCT_DESCRIPTION, image=OG_IMAGE, on_load=ProductState.load)
app.add_page(find_shop_page, route="/find-shop", title=f"Find our shop | {SHOP_TITLE}", description=FIND_SHOP_DESCRIPTION, image=OG_IMAGE,
             on_load=ShopMapState.load, context={"sitemap": {"priority": 0.8, "changefreq": "monthly"}})
app.add_page(login_page, route="/login", title=f"Sign in | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX_LOGIN,
             on_load=AuthState.login_page_load, context=HIDE_FROM_SITEMAP)
app.add_page(dashboard_page, route="/admin", title=f"Dashboard | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=DashboardState.load)
app.add_page(products_page, route="/admin/products", title=f"Products | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=ProductsState.load)
app.add_page(product_form_page, route="/admin/products/edit", title=f"Product | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=ProductFormState.load)
app.add_page(stock_page, route="/admin/stock", title=f"Stock | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=StockState.load)
app.add_page(inbox_page, route="/admin/inbox", title=f"Enquiries | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=InboxState.load)
app.add_page(staff_page, route="/admin/staff", title=f"Staff | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=StaffState.load)
app.add_page(settings_page, route="/admin/settings", title=f"Settings | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=[SettingsState.load, InvoiceSettingsState.load, WhatsAppSettingsState.load])
app.add_page(billing_page, route="/admin/billing", title=f"Billing | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=BillingState.load)
app.add_page(customers_page, route="/admin/customers", title=f"Customers | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=CustomersState.load)
app.add_page(invoices_page, route="/admin/invoices", title=f"Invoices | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=InvoicesState.load)
app.add_page(invoice_view_page, route="/admin/invoices/[iid]", title=f"Invoice | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=InvoiceViewState.load)
app.add_page(payments_page, route="/admin/payments", title=f"Payments | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=PaymentsState.load)
app.add_page(gallery_page, route="/gallery", title=f"Gallery | {SHOP_TITLE}", description="Photos from Mahalaxmi Agro Services: shop, products, crops and offers.", image=OG_IMAGE,
             on_load=GalleryState.load, context={"sitemap": {"priority": 0.6, "changefreq": "weekly"}})
app.add_page(gallery_admin_page, route="/admin/gallery", title=f"Gallery | {SHOP_TITLE}", image=OG_IMAGE, meta=NOINDEX, context=HIDE_FROM_SITEMAP, on_load=GalleryAdminState.load)

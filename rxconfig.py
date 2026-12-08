import reflex as rx

config = rx.Config(
    app_name="mahalaxmi_agro",
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[
        rx.plugins.RadixThemesPlugin(
            theme=rx.theme(
                appearance="inherit",
                accent_color="green",
                gray_color="sage",
                radius="large",
                has_background=False,
            )
        ),
        rx.plugins.SitemapPlugin(trailing_slash="always"),  # the server redirects /find-shop to /find-shop/, so list the final address
    ],
)

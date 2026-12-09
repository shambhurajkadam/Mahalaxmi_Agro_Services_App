"""Screen text in Marathi (default), Hindi and English.

Each entry is  key -> (marathi, hindi, english).  Texts with {n}, {t}, {p}
are filled in by the caller. Add a new language by adding one more item to
each tuple and one letter to LANG_INDEX."""

from __future__ import annotations

from . import config

LANG_INDEX = {"mr": 0, "hi": 1, "en": 2}

_T: dict[str, tuple[str, str, str]] = {
    # ---------------------------------------------------------------- shared
    "lang_name_mr": ("मराठी", "मराठी", "मराठी"),
    "lang_name_hi": ("हिंदी", "हिंदी", "हिंदी"),
    "lang_name_en": ("English", "English", "English"),
    "call": ("कॉल करा", "कॉल करें", "Call"),
    "whatsapp": ("WhatsApp", "WhatsApp", "WhatsApp"),
    "cancel": ("रद्द करा", "रद्द करें", "Cancel"),
    "close": ("बंद करा", "बंद करें", "Close"),
    "loading": ("लोड होत आहे…", "लोड हो रहा है…", "Loading…"),
    "err_network": (
        "इंटरनेट अडचण आहे. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "इंटरनेट में समस्या है। थोड़ी देर बाद फिर कोशिश करें।",
        "Network problem. Please try again in a moment.",
    ),
    "err_generic": (
        "काहीतरी चुकले. पुन्हा प्रयत्न करा.",
        "कुछ गड़बड़ हुई। फिर कोशिश करें।",
        "Something went wrong. Please try again.",
    ),
    # ------------------------------------------------------------- catalogue
    "owner_login": ("मालक लॉगिन", "मालिक लॉगिन", "Owner login"),
    "search_placeholder": (
        "खत, औषध, बियाणे शोधा",
        "खाद, दवा, बीज खोजें",
        "Search fertilizer, pesticide, seeds",
    ),
    "all_categories": ("सर्व", "सभी", "All"),
    "best_sellers": ("जास्त विकली जाणारी", "ज़्यादा बिकने वाले", "Best sellers"),
    "products_count": ("{n} उत्पादने", "{n} उत्पाद", "{n} products"),
    "in_stock": ("उपलब्ध", "उपलब्ध", "In stock"),
    "low_stock": ("कमी साठा", "कम स्टॉक", "Low stock"),
    "only_n_left": ("फक्त {n} शिल्लक", "केवल {n} बचे", "Only {n} left"),
    "out_of_stock": ("साठा संपला", "स्टॉक खत्म", "Out of stock"),
    "mrp": ("MRP", "MRP", "MRP"),
    "percent_off": ("{p}% सूट", "{p}% छूट", "{p}% off"),
    "enquire": ("चौकशी करा", "पूछताछ करें", "Enquire"),
    "enquiry_title": ("उत्पादनाबद्दल चौकशी", "उत्पाद के बारे में पूछताछ", "Product enquiry"),
    "enquiry_hint": (
        "तुमचे नाव आणि मोबाईल नंबर द्या. दुकानातून तुम्हाला संपर्क केला जाईल.",
        "अपना नाम और मोबाइल नंबर दें। दुकान से आपसे संपर्क किया जाएगा।",
        "Share your name and mobile number. The shop will contact you.",
    ),
    "your_name": ("तुमचे नाव", "आपका नाम", "Your name"),
    "mobile": ("मोबाईल नंबर", "मोबाइल नंबर", "Mobile number"),
    "message_optional": ("संदेश (ऐच्छिक)", "संदेश (वैकल्पिक)", "Message (optional)"),
    "send_enquiry": ("चौकशी पाठवा", "पूछताछ भेजें", "Send enquiry"),
    "sending": ("पाठवत आहे…", "भेज रहे हैं…", "Sending…"),
    "enquiry_sent": (
        "चौकशी पाठवली. दुकानातून लवकरच संपर्क केला जाईल.",
        "पूछताछ भेज दी गई। दुकान से जल्द संपर्क किया जाएगा।",
        "Enquiry sent. The shop will contact you soon.",
    ),
    "err_invalid_phone": (
        "10 अंकी भारतीय मोबाईल नंबर टाका.",
        "10 अंकों का भारतीय मोबाइल नंबर दें।",
        "Enter a 10-digit Indian mobile number.",
    ),
    "err_invalid_name": ("कृपया तुमचे नाव टाका.", "कृपया अपना नाम दें।", "Please enter your name."),
    "err_message_too_long": (
        "संदेश खूप मोठा आहे.",
        "संदेश बहुत लंबा है।",
        "The message is too long.",
    ),
    "err_rate_limited": (
        "खूप चौकशा झाल्या आहेत. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "बहुत ज़्यादा अनुरोध हुए हैं। थोड़ी देर बाद फिर कोशिश करें।",
        "Too many enquiries. Please try again in a little while.",
    ),
    "err_item_not_found": (
        "हे उत्पादन आता यादीत नाही.",
        "यह उत्पाद अब सूची में नहीं है।",
        "This product is no longer listed.",
    ),
    "enquiry_whatsapp_text": (
        "नमस्कार, मला {item} बद्दल चौकशी करायची आहे.",
        "नमस्ते, मुझे {item} के बारे में पूछताछ करनी है।",
        "Hello, I would like to enquire about {item}.",
    ),
    "empty_search": (
        "या शोधासाठी उत्पादन सापडले नाही.",
        "इस खोज के लिए कोई उत्पाद नहीं मिला।",
        "No products match your search.",
    ),
    "empty_catalog": (
        "उत्पादन यादी लवकरच येथे दिसेल. तोपर्यंत थेट दुकानात संपर्क करा.",
        "उत्पाद सूची जल्द ही यहाँ दिखेगी। तब तक सीधे दुकान से संपर्क करें।",
        "The product list will appear here soon. Until then, contact the shop directly.",
    ),
    "last_updated": ("शेवटचे अपडेट", "आखिरी अपडेट", "Last updated"),
    "stale_warning": (
        "इंटरनेट अडचणीमुळे ताजा साठा दिसत नसेल. शेवटचे अपडेट: {t}",
        "इंटरनेट की समस्या के कारण ताज़ा स्टॉक नहीं दिख रहा होगा। आखिरी अपडेट: {t}",
        "Can't refresh right now, so stock may be out of date. Last updated: {t}",
    ),
    "never_synced": (
        "इंटरनेट अडचणीमुळे उत्पादन यादी लोड झाली नाही.",
        "इंटरनेट की समस्या के कारण उत्पाद सूची लोड नहीं हुई।",
        "The product list could not be loaded because of a network problem.",
    ),
    "show_more": ("आणखी दाखवा", "और दिखाएँ", "Show more"),
    "table_view": ("तक्ता दाखवा", "तालिका दिखाएँ", "Show as table"),
    "chart_view": ("आलेख दाखवा", "ग्राफ़ दिखाएँ", "Show as chart"),
    "col_day": ("दिवस", "दिन", "Day"),
    "retry": ("पुन्हा प्रयत्न करा", "फिर कोशिश करें", "Try again"),
    "price_note": (
        "किंमत व साठा दुकानाने ठरवलेला आहे; दुकानात बदलू शकतो.",
        "कीमत और स्टॉक दुकान तय करती है; दुकान पर बदल सकते हैं।",
        "Prices and stock are set by the shop and may change at the counter.",
    ),
    "visit_us": ("दुकानाला भेट द्या", "दुकान पर आइए", "Visit the shop"),
    "dark_mode": ("गडद / फिकट", "गहरा / हल्का", "Dark / light"),
    # ----------------------------------------------------------------- login
    "login_title": ("मालक लॉगिन", "मालिक लॉगिन", "Owner login"),
    "login_sub": (
        "दुकानाचे व्यवस्थापन पाहण्यासाठी लॉगिन करा.",
        "दुकान का प्रबंधन देखने के लिए लॉगिन करें।",
        "Sign in to manage the shop.",
    ),
    "email": ("ईमेल", "ईमेल", "Email"),
    "password": ("पासवर्ड", "पासवर्ड", "Password"),
    "sign_in": ("लॉगिन करा", "लॉगिन करें", "Sign in"),
    "signing_in": ("लॉगिन होत आहे…", "लॉगिन हो रहा है…", "Signing in…"),
    "create_owner_account": ("मालकाचे खाते तयार करा", "मालिक का खाता बनाएँ", "Create owner account"),
    "first_time": (
        "पहिल्यांदाच वापरताय? मालकाच्या ईमेलने खाते तयार करा.",
        "पहली बार? मालिक के ईमेल से खाता बनाएँ।",
        "First time? Create the owner account with the owner's email.",
    ),
    "have_account": ("खाते आहे? लॉगिन करा", "खाता है? लॉगिन करें", "Have an account? Sign in"),
    "forgot_password": ("पासवर्ड विसरलात?", "पासवर्ड भूल गए?", "Forgot password?"),
    "reset_sent": (
        "पासवर्ड बदलण्याची लिंक ईमेलवर पाठवली आहे.",
        "पासवर्ड बदलने की लिंक ईमेल पर भेज दी गई है।",
        "A password reset link was sent to your email.",
    ),
    "enter_email_first": (
        "आधी ईमेल टाका.",
        "पहले ईमेल दें।",
        "Enter your email first.",
    ),
    "confirm_email_sent": (
        "खात्री करण्यासाठी ईमेलवर लिंक पाठवली आहे. ती उघडा, मग लॉगिन करा.",
        "पुष्टि के लिए ईमेल पर लिंक भेजी गई है। उसे खोलें, फिर लॉगिन करें।",
        "A confirmation link was sent to your email. Open it, then sign in.",
    ),
    "err_invalid_credentials": (
        "ईमेल किंवा पासवर्ड चुकीचा आहे.",
        "ईमेल या पासवर्ड गलत है।",
        "Wrong email or password.",
    ),
    "err_email_not_confirmed": (
        "ईमेल अजून पक्का केलेला नाही. ईमेलमधील लिंक उघडा.",
        "ईमेल की पुष्टि नहीं हुई है। ईमेल में आई लिंक खोलें।",
        "Email isn't confirmed yet. Open the link sent to your email.",
    ),
    "err_not_authorized": (
        "या खात्याला दुकान व्यवस्थापनाची परवानगी नाही.",
        "इस खाते को दुकान प्रबंधन की अनुमति नहीं है।",
        "This account doesn't have access to manage the shop.",
    ),
    "err_staff_soon": (
        "कर्मचारी स्क्रीन पुढील अपडेटमध्ये येतील. सध्या फक्त मालक लॉगिन करू शकतात.",
        "स्टाफ स्क्रीन अगले अपडेट में आएँगी। अभी केवल मालिक लॉगिन कर सकते हैं।",
        "Staff screens arrive in the next update. For now only the owner can sign in.",
    ),
    "err_owner_email_only": (
        "पहिले खाते फक्त मालकाच्या ईमेलनेच तयार करता येते. कर्मचाऱ्यांची खाती मालक तयार करतो.",
        "पहला खाता केवल मालिक के ईमेल से बनता है। स्टाफ के खाते मालिक बनाता है।",
        "Only the owner's email can create the first account. Staff accounts are created by the owner.",
    ),
    "err_weak_password": (
        "पासवर्ड किमान 8 अक्षरांचा असावा.",
        "पासवर्ड कम से कम 8 अक्षर का होना चाहिए।",
        "Password must be at least 8 characters.",
    ),
    "err_email_required": ("ईमेल टाका.", "ईमेल दें।", "Enter your email."),
    "err_already_registered": (
        "हा ईमेल आधीच नोंदणीकृत आहे. लॉगिन करा किंवा पासवर्ड रीसेट करा.",
        "यह ईमेल पहले से दर्ज है। लॉगिन करें या पासवर्ड रीसेट करें।",
        "This email is already registered. Sign in or reset the password.",
    ),
    "err_signup_closed": (
        "नवीन खाती सध्या बंद आहेत. मालकाचे खाते आधीच तयार असल्यास लॉगिन करा.",
        "नए खाते अभी बंद हैं। मालिक का खाता पहले से बना हो तो लॉगिन करें।",
        "New sign-ups are closed. If the owner account exists, sign in instead.",
    ),
    "err_rate": (
        "खूप प्रयत्न झाले. थोड्या वेळाने पुन्हा करा.",
        "बहुत ज़्यादा कोशिशें हुईं। थोड़ी देर बाद फिर करें।",
        "Too many attempts. Please wait a little and try again.",
    ),
    "reset_title": ("नवीन पासवर्ड", "नया पासवर्ड", "Set a new password"),
    "new_password": ("नवीन पासवर्ड (किमान 8 अक्षरे)", "नया पासवर्ड (कम से कम 8 अक्षर)", "New password (at least 8 characters)"),
    "save_password": ("पासवर्ड जतन करा", "पासवर्ड सहेजें", "Save password"),
    "password_changed": (
        "पासवर्ड बदलला आहे. आता लॉगिन करा.",
        "पासवर्ड बदल गया है। अब लॉगिन करें।",
        "Password changed. You can sign in now.",
    ),
    "err_reset_link": (
        "ही लिंक चुकीची किंवा जुनी आहे. 'पासवर्ड विसरलात?' वापरून नवीन लिंक मागवा.",
        "यह लिंक गलत या पुरानी है। 'पासवर्ड भूल गए?' से नई लिंक मँगवाएँ।",
        "This link is wrong or has expired. Use 'Forgot password?' to get a new one.",
    ),
    "go_to_login": ("लॉगिन पानावर जा", "लॉगिन पेज पर जाएँ", "Go to sign in"),
    "sign_out": ("बाहेर पडा", "साइन आउट", "Sign out"),
    "back_to_catalogue": ("उत्पादन यादी पहा", "उत्पाद सूची देखें", "View product catalogue"),
    "checking_session": ("तपासत आहे…", "जाँच हो रही है…", "Checking…"),
    # ------------------------------------------------------------- dashboard
    "nav_dashboard": ("डॅशबोर्ड", "डैशबोर्ड", "Dashboard"),
    "dash_title": ("आजचा आढावा", "आज का सार", "Today at a glance"),
    "refresh": ("ताजे करा", "रीफ़्रेश करें", "Refresh"),
    "updated_at": ("अपडेट: {t}", "अपडेट: {t}", "Updated {t}"),
    "sec_sales": ("विक्री व नफा", "बिक्री और मुनाफ़ा", "Sales and profit"),
    "today_sales": ("आजची विक्री", "आज की बिक्री", "Today's sales"),
    "bills_n": ("{n} बिले", "{n} बिल", "{n} bills"),
    "month_sales": ("या महिन्याची विक्री", "इस महीने की बिक्री", "This month's sales"),
    "gross_profit_today": ("आजचा एकूण नफा", "आज का सकल मुनाफ़ा", "Today's gross profit"),
    "gross_profit_month": ("महिन्याचा एकूण नफा", "महीने का सकल मुनाफ़ा", "Month's gross profit"),
    "expenses_month": ("महिन्याचा खर्च", "महीने का खर्च", "Month's expenses"),
    "net_profit_month": ("महिन्याचा निव्वळ नफा", "महीने का शुद्ध मुनाफ़ा", "Month's net profit"),
    "missing_cost_warning": (
        "या महिन्यातील {n} विक्री नोंदींना खरेदी किंमत नाही, त्यामुळे नफा प्रत्यक्षापेक्षा जास्त दिसू शकतो.",
        "इस महीने की {n} बिक्री प्रविष्टियों में खरीद मूल्य नहीं है, इसलिए मुनाफ़ा वास्तविक से ज़्यादा दिख सकता है।",
        "{n} sale lines this month have no purchase price, so profit may look higher than it is.",
    ),
    "sec_stock": ("साठा", "स्टॉक", "Stock"),
    "products": ("उत्पादने", "उत्पाद", "Products"),
    "units": ("एकूण नग", "कुल इकाइयाँ", "Units in stock"),
    "stock_value": ("साठ्याची किंमत (खरेदी दराने)", "स्टॉक मूल्य (खरीद दर पर)", "Stock value (at cost)"),
    "low_stock_n": ("कमी साठा", "कम स्टॉक", "Low stock"),
    "out_of_stock_n": ("साठा संपलेले", "स्टॉक खत्म", "Out of stock"),
    "expiring": ("मुदत संपत आलेली", "जल्द एक्सपायर होने वाले", "Expiring soon"),
    "expired": ("मुदत संपलेली", "एक्सपायर हो चुके", "Expired"),
    "sec_dues": ("उधारी व खरेदी", "उधारी और खरीद", "Credit and purchases"),
    "customers": ("ग्राहक", "ग्राहक", "Customers"),
    "credit_out": ("ग्राहकांकडील उधारी", "ग्राहकों की उधारी", "Owed by customers"),
    "supplier_out": ("पुरवठादारांना देणे", "सप्लायर को देना", "Owed to suppliers"),
    "purchases_today": ("आजची खरेदी", "आज की खरीद", "Today's purchases"),
    "purchases_month": ("महिन्याची खरेदी", "महीने की खरीद", "Month's purchases"),
    "sec_trend": ("गेल्या 14 दिवसांची विक्री", "पिछले 14 दिनों की बिक्री", "Last 14 days"),
    "legend_sales": ("विक्री", "बिक्री", "Sales"),
    "legend_profit": ("एकूण नफा", "सकल मुनाफ़ा", "Gross profit"),
    "no_trend": (
        "अजून विक्री नोंदवलेली नाही. पहिले बिल झाल्यावर आलेख येथे दिसेल.",
        "अभी तक कोई बिक्री दर्ज नहीं हुई। पहला बिल बनते ही ग्राफ़ यहाँ दिखेगा।",
        "No sales yet. The chart will appear after the first bill.",
    ),
    "err_load": (
        "माहिती लोड होऊ शकली नाही. 'ताजे करा' दाबा.",
        "जानकारी लोड नहीं हो सकी। 'रीफ़्रेश करें' दबाएँ।",
        "Couldn't load the figures. Press Refresh.",
    ),
    "session_expired": (
        "सेशन संपले आहे. पुन्हा लॉगिन करा.",
        "सेशन समाप्त हो गया है। फिर से लॉगिन करें।",
        "Your session has ended. Please sign in again.",
    ),
    "owner_label": ("मालक", "मालिक", "Owner"),
}


from .i18n_extra import EXTRA as _EXTRA  # noqa: E402

_T.update(_EXTRA)
from .i18n_farmer import FARMER as _FARMER  # noqa: E402

_T.update(_FARMER)
from .i18n_admin import ADMIN as _ADMIN  # noqa: E402

_T.update(_ADMIN)
from .i18n_admin2 import ADMIN2 as _ADMIN2  # noqa: E402

_T.update(_ADMIN2)
from .i18n_admin3 import ADMIN3 as _ADMIN3  # noqa: E402

_T.update(_ADMIN3)
from .i18n_v4 import V4 as _V4  # noqa: E402

_T.update(_V4)

from .i18n_v5 import V5 as _V5  # noqa: E402

_T.update(_V5)


def text(lang: str, key: str, **values: object) -> str:
    """One text in one language; unknown keys come back as the key itself."""
    entry = _T.get(key)
    if entry is None:
        return key
    out = entry[LANG_INDEX.get(lang, 0)]
    return out.format(**values) if values else out


def bundle(lang: str) -> dict[str, str]:
    """All texts for one language (used by screens as `State.tr["key"]`)."""
    idx = LANG_INDEX.get(lang, 0)
    return {k: v[idx] for k, v in _T.items()}


def shop_name(lang: str, names: dict[str, str] | None = None) -> str:
    names = names or {}
    if lang == "en":
        return names.get("en") or config.SHOP_NAME_EN
    return names.get("mr") or config.SHOP_NAME_MR


def pick(lang: str, row: dict, base: str) -> str:
    """Pick name/name_mr/name_hi style fields with fallback to English then any."""
    order = {"mr": ("_mr", "", "_hi"), "hi": ("_hi", "_mr", ""), "en": ("", "_mr", "_hi")}[lang if lang in LANG_INDEX else "mr"]
    for suffix in order:
        value = row.get(f"{base}{suffix}")
        if value:
            return str(value)
    return ""

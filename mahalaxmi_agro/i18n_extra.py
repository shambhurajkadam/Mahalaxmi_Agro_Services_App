"""More screen texts (same format as i18n.py: key -> (marathi, hindi, english)).
Keys here replace an older text of the same name in i18n.py."""

EXTRA: dict[str, tuple[str, str, str]] = {
    # ----------------------------------------------------------------- login
    "login_title": ("लॉगिन", "लॉगिन", "Sign in"),
    "login_sub": (
        "मालक व कर्मचाऱ्यांसाठी. तुमचा लॉगिन आयडी व पासवर्ड टाका.",
        "मालिक और स्टाफ के लिए। अपना लॉगिन आईडी और पासवर्ड दें।",
        "For the owner and staff. Enter your Login ID and password.",
    ),
    "login_id": ("लॉगिन आयडी", "लॉगिन आईडी", "Login ID"),
    "err_login_required": ("लॉगिन आयडी टाका.", "लॉगिन आईडी दें।", "Enter your Login ID."),
    "err_invalid_credentials": (
        "लॉगिन आयडी किंवा पासवर्ड चुकीचा आहे.",
        "लॉगिन आईडी या पासवर्ड गलत है।",
        "Wrong Login ID or password.",
    ),
    "forgot_hint": (
        "पासवर्ड विसरलात? कर्मचाऱ्यांनी मालकाला सांगावे; मालकाने दुकान चालवणाऱ्या तंत्रज्ञाशी संपर्क करावा.",
        "पासवर्ड भूल गए? स्टाफ मालिक को बताए; मालिक ऐप चलाने वाले तकनीशियन से संपर्क करे।",
        "Forgot your password? Staff ask the owner. The owner contacts whoever runs this app.",
    ),
    "staff_label": ("कर्मचारी", "स्टाफ", "Staff"),
    "change_password": ("पासवर्ड बदला", "पासवर्ड बदलें", "Change password"),
    "password_changed_short": ("पासवर्ड बदलला आहे.", "पासवर्ड बदल गया है।", "Password changed."),
    # ------------------------------------------------------------------- nav
    "nav_products": ("उत्पादने", "उत्पाद", "Products"),
    "nav_stock": ("साठा", "स्टॉक", "Stock"),
    "nav_billing": ("बिलिंग", "बिलिंग", "Billing"),
    "nav_customers": ("ग्राहक", "ग्राहक", "Customers"),
    "nav_purchases": ("खरेदी", "खरीद", "Purchases"),
    "nav_reports": ("अहवाल", "रिपोर्ट", "Reports"),
    "nav_inbox": ("सूचना व चौकशी", "सूचनाएँ व पूछताछ", "Inbox"),
    "nav_staff": ("कर्मचारी", "स्टाफ", "Staff"),
    "nav_settings": ("सेटिंग्ज", "सेटिंग्स", "Settings"),
    # ------------------------------------------------------------ farmer: map
    "find_us": ("आमचे दुकान", "हमारी दुकान", "Find the shop"),
    "open_in_maps": ("Google Maps मध्ये उघडा", "Google Maps में खोलें", "Open in Google Maps"),
    "get_directions": ("दिशा दाखवा", "रास्ता दिखाएँ", "Get directions"),
    "how_far": ("माझ्यापासून अंतर", "मुझसे दूरी", "How far am I?"),
    "locating": ("तुमचे ठिकाण शोधत आहे…", "आपकी लोकेशन खोज रहे हैं…", "Finding your location…"),
    "distance_result": (
        "दुकान तुमच्यापासून सुमारे {km} किमी अंतरावर आहे (सरळ रेषेत).",
        "दुकान आपसे लगभग {km} किमी दूर है (सीधी दूरी)।",
        "The shop is about {km} km from you (straight line).",
    ),
    "location_denied": (
        "ठिकाणाची परवानगी मिळाली नाही. फोनच्या सेटिंगमध्ये ब्राउझरला Location परवानगी द्या.",
        "लोकेशन की अनुमति नहीं मिली। फ़ोन की सेटिंग में ब्राउज़र को Location की अनुमति दें।",
        "Location permission was not given. Allow Location for this browser in your phone settings.",
    ),
    "location_unavailable": (
        "तुमचे ठिकाण मिळू शकले नाही. फोनमध्ये Location (GPS) चालू करून पुन्हा प्रयत्न करा.",
        "आपकी लोकेशन नहीं मिल सकी। फोन में Location (GPS) चालू करके फिर कोशिश करें।",
        "Couldn't get your location. Turn on Location (GPS) in your phone and try again.",
    ),
}

"""WhatsApp invoices (sending the bill / payment receipt as a PDF on WhatsApp): key -> (marathi, hindi, english)."""

V5: dict[str, tuple[str, str, str]] = {}


def _add(entries: dict[str, tuple[str, str, str]]) -> None:
    V5.update(entries)


# ------------------------------------------------------------------ statuses, sources, times
_add({
    "wa_st_pending": ("प्रलंबित", "लंबित", "Pending"),
    "wa_st_sending": ("पाठवत आहे", "भेजा जा रहा है", "Sending"),
    "wa_st_sent": ("पाठवले", "भेज दिया", "Sent"),
    "wa_st_delivered": ("पोहोचले", "पहुँच गया", "Delivered"),
    "wa_st_read": ("वाचले", "पढ़ लिया", "Read"),
    "wa_st_failed": ("अयशस्वी", "विफल", "Failed"),
    "wa_src_auto": ("आपोआप", "अपने-आप", "Automatic"),
    "wa_src_manual": ("हाताने", "हाथ से", "Manual"),
    "wa_src_resend": ("पुन्हा पाठवले", "दोबारा भेजा", "Sent again"),
    "wa_src_retry": ("पुन्हा प्रयत्न", "फिर कोशिश", "Retry"),
    "wa_t_sent": ("पाठवले", "भेजा", "Sent"),
    "wa_t_delivered": ("पोहोचले", "पहुँचा", "Delivered"),
    "wa_t_read": ("वाचले", "पढ़ा", "Read"),
    "wa_kind_invoice": ("बिल", "बिल", "Invoice"),
    "wa_kind_receipt": ("पेमेंट पावती {no}", "भुगतान रसीद {no}", "Payment receipt {no}"),
    "wa_conn_not_configured": ("जोडलेले नाही", "जुड़ा नहीं है", "Not connected"),
    "wa_conn_connected": ("जोडलेले आहे", "जुड़ा है", "Connected"),
    "wa_conn_failed": ("जोडणी अयशस्वी", "कनेक्शन विफल", "Connection failed"),
})

# ------------------------------------------------------------------ the invoice screen
_add({
    "wa_title": ("WhatsApp वितरण", "WhatsApp डिलीवरी", "WhatsApp delivery"),
    "wa_number": ("WhatsApp नंबर", "WhatsApp नंबर", "WhatsApp number"),
    "wa_status": ("स्थिती", "स्थिति", "Status"),
    "wa_when": ("तारीख व वेळ", "तारीख और समय", "Date and time"),
    "wa_msg_id": ("मेसेज आयडी", "मैसेज आईडी", "Message ID"),
    "wa_sent_by": ("पाठवणारा", "भेजने वाला", "Sent by"),
    "wa_not_sent": (
        "हे बिल अजून WhatsApp वर पाठवलेले नाही.",
        "यह बिल अभी WhatsApp पर नहीं भेजा गया है।",
        "This invoice has not been sent on WhatsApp yet.",
    ),
    "wa_not_setup": (
        "WhatsApp वर पाठवणे अजून सुरू केलेले नाही. मालक सेटिंग्जमध्ये जोडणी करू शकतात.",
        "WhatsApp पर भेजना अभी शुरू नहीं किया गया है। मालिक सेटिंग्स में कनेक्शन जोड़ सकते हैं।",
        "WhatsApp sending is not set up yet. The owner can connect it in Settings.",
    ),
    "wa_open_settings": ("सेटिंग्ज उघडा", "सेटिंग्स खोलें", "Open Settings"),
    "wa_btn_send_invoice": ("बिल WhatsApp वर पाठवा", "बिल WhatsApp पर भेजें", "Send invoice on WhatsApp"),
    "wa_btn_resend": ("पुन्हा पाठवा", "दोबारा भेजें", "Send again"),
    "wa_btn_change": ("WhatsApp नंबर बदला", "WhatsApp नंबर बदलें", "Change WhatsApp number"),
    "wa_btn_retry": ("पुन्हा प्रयत्न करा", "फिर कोशिश करें", "Retry"),
    "wa_btn_refresh": ("स्थिती तपासा", "स्थिति देखें", "Refresh status"),
    "wa_btn_send": ("पाठवा", "भेजें", "Send"),
    "wa_btn_send_again": ("पुन्हा पाठवा", "दोबारा भेजें", "Send again"),
    "wa_btn_receipt": ("पावती पाठवा", "रसीद भेजें", "Send receipt"),
    "wa_btn_receipt_again": ("पावती पुन्हा पाठवा", "रसीद दोबारा भेजें", "Send receipt again"),
    "wa_receipts": ("पेमेंट पावत्या", "भुगतान रसीदें", "Payment receipts"),
    "wa_history": ("पाठवण्याचा इतिहास", "भेजने का इतिहास", "Sending history"),
    "wa_sending_now": ("पाठवत आहे…", "भेज रहे हैं…", "Sending…"),
    "wa_dlg_send": ("बिल WhatsApp वर पाठवा", "बिल WhatsApp पर भेजें", "Send invoice on WhatsApp"),
    "wa_dlg_resend": ("बिल पुन्हा पाठवायचे?", "बिल दोबारा भेजें?", "Send this invoice again?"),
    "wa_dlg_change": ("WhatsApp नंबर बदला", "WhatsApp नंबर बदलें", "Change WhatsApp number"),
    "wa_dlg_receipt": ("पेमेंट पावती पाठवा", "भुगतान रसीद भेजें", "Send payment receipt"),
    "wa_dlg_hint": (
        "ग्राहकाला बिलाचा PDF WhatsApp वर जाईल.",
        "ग्राहक को बिल का PDF WhatsApp पर जाएगा।",
        "The customer will get the invoice PDF on WhatsApp.",
    ),
    "wa_dlg_hint_receipt": (
        "ग्राहकाला पैसे मिळाल्याची पावती आणि अद्ययावत बिल (PDF) जाईल.",
        "ग्राहक को पैसे मिलने की रसीद और अपडेट किया हुआ बिल (PDF) जाएगा।",
        "The customer will get the payment receipt with the updated invoice (PDF).",
    ),
    "wa_dlg_resend_hint": (
        "हे आधीच {number} वर पाठवले आहे ({when}). पुन्हा पाठवल्यास ग्राहकाला दुसरा मेसेज जाईल.",
        "यह पहले ही {number} पर भेजा जा चुका है ({when})। दोबारा भेजने पर ग्राहक को दूसरा मैसेज जाएगा।",
        "This was already sent to {number} ({when}). Sending again gives the customer a second message.",
    ),
    "wa_number_ok": ("नंबर बरोबर आहे", "नंबर सही है", "Number looks good"),
    "wa_consent_label": (
        "ग्राहकाने या नंबरवर WhatsApp वर बिल मिळवायला होकार दिला आहे",
        "ग्राहक ने इस नंबर पर WhatsApp पर बिल पाने की सहमति दी है",
        "The customer agrees to receive invoices on this WhatsApp number",
    ),
    "wa_remember_label": (
        "हा नंबर ग्राहकासाठी लक्षात ठेवा",
        "यह नंबर ग्राहक के लिए सेव करें",
        "Remember this number for the customer",
    ),
    "inv_whatsapp": ("WhatsApp चॅट उघडा", "WhatsApp चैट खोलें", "Open WhatsApp chat"),
})

# ------------------------------------------------------------------ billing screen
_add({
    "wa_bill_title": ("WhatsApp वर बिल", "WhatsApp पर बिल", "WhatsApp invoice"),
    "wa_bill_no_number": (
        "WhatsApp नंबर नाही — बिल WhatsApp वर जाणार नाही. नंबर लिहा किंवा तसेच ठेवा.",
        "WhatsApp नंबर नहीं है — बिल WhatsApp पर नहीं जाएगा। नंबर लिखें या ऐसे ही रहने दें।",
        "No WhatsApp number — the invoice will not be sent on WhatsApp. Type a number, or leave it empty.",
    ),
    "wa_registered_ok": (
        "ग्राहकाचा नोंदवलेला WhatsApp नंबर (होकार मिळालेला)",
        "ग्राहक का दर्ज WhatsApp नंबर (सहमति मिली हुई)",
        "The customer's registered WhatsApp number (agreed)",
    ),
    "wa_bill_auto": (
        "बिल सेव्ह केल्यावर ते आपोआप WhatsApp वर जाईल.",
        "बिल सेव होते ही वह अपने-आप WhatsApp पर जाएगा।",
        "The invoice will be sent on WhatsApp automatically after saving.",
    ),
    "wa_bill_manual": (
        "बिल सेव्ह केल्यावर 'बिल WhatsApp वर पाठवा' बटण दाबा.",
        "बिल सेव होने के बाद 'बिल WhatsApp पर भेजें' बटन दबाएँ।",
        "After saving, press the Send invoice on WhatsApp button.",
    ),
    "wa_done_none": (
        "WhatsApp नंबर नव्हता, म्हणून काही पाठवले नाही. बिल उघडून नंबर टाकून पाठवता येईल.",
        "WhatsApp नंबर नहीं था, इसलिए कुछ नहीं भेजा। बिल खोलकर नंबर डालकर भेज सकते हैं।",
        "There was no WhatsApp number, so nothing was sent. Open the invoice to add a number and send it.",
    ),
    "wa_done_sending": (
        "WhatsApp वर बिल पाठवत आहे:",
        "WhatsApp पर बिल भेजा जा रहा है:",
        "Sending the invoice on WhatsApp to",
    ),
    "wa_done_ready": (
        "बिल अजून पाठवलेले नाही. पाठवण्याचा नंबर:",
        "बिल अभी भेजा नहीं गया। भेजने का नंबर:",
        "The invoice is not sent yet. It will go to",
    ),
    "wa_done_sent": (
        "बिल WhatsApp वर पाठवले ({number}).",
        "बिल WhatsApp पर भेज दिया ({number})।",
        "Invoice sent on WhatsApp to {number}.",
    ),
    "wa_dup_known": (
        "हा मेसेज आधीच नोंदवला आहे. स्थिती: {status}.",
        "यह मैसेज पहले ही दर्ज है। स्थिति: {status}।",
        "This message is already on record. Status: {status}.",
    ),
    "wa_auto_receipt_nonumber": (
        "पैसे नोंदवले. पावती WhatsApp वर पाठवली नाही — या ग्राहकाचा WhatsApp नंबर नाही.",
        "पैसे दर्ज हो गए। रसीद WhatsApp पर नहीं भेजी — इस ग्राहक का WhatsApp नंबर नहीं है।",
        "Payment saved. The receipt was not sent on WhatsApp — there is no WhatsApp number for this customer.",
    ),
    "wa_auto_receipt_done": ("पैसे नोंदवले. {result}", "पैसे दर्ज हो गए। {result}", "Payment saved. {result}"),
})

# ------------------------------------------------------------------ customers
_add({
    "wa_cust_edit": ("WhatsApp", "WhatsApp", "WhatsApp"),
    "wa_cust_title": ("ग्राहकाचा WhatsApp नंबर", "ग्राहक का WhatsApp नंबर", "Customer's WhatsApp number"),
    "wa_cust_hint": (
        "ग्राहकाने होकार दिला असेल तरच खूण करा. नंबर रिकामा ठेवला तर तो काढला जाईल.",
        "ग्राहक ने सहमति दी हो तभी टिक करें। नंबर खाली छोड़ने पर वह हट जाएगा।",
        "Tick only if the customer agreed. Leave the number empty to remove it.",
    ),
    "wa_cust_agreed": ("होकार", "सहमति", "Agreed"),
    "wa_cust_not_agreed": ("होकार नाही", "सहमति नहीं", "Not agreed"),
    "wa_cust_saved": ("WhatsApp नंबर जतन केला.", "WhatsApp नंबर सेव हो गया।", "WhatsApp number saved."),
    "wa_use_label": (
        "या नंबरवर WhatsApp बिल पाठवायला वापरा (ग्राहकाने होकार दिला आहे)",
        "इस नंबर को WhatsApp बिल भेजने के लिए इस्तेमाल करें (ग्राहक ने सहमति दी है)",
        "Use this number for WhatsApp invoices (the customer agreed)",
    ),
})

# ------------------------------------------------------------------ errors (from the app, the Edge Function and the database)
_add({
    "wa_err_generic": (
        "WhatsApp वर पाठवता आले नाही. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "WhatsApp पर नहीं भेज सके। थोड़ी देर बाद फिर कोशिश करें।",
        "Could not send on WhatsApp. Try again in a little while.",
    ),
    "wa_err_network": (
        "सर्व्हरकडून उत्तर आले नाही. बिल गेले आहे का ते 'स्थिती तपासा' ने पाहा, मगच पुन्हा पाठवा.",
        "सर्वर से जवाब नहीं आया। 'स्थिति देखें' से जाँचें कि बिल गया या नहीं, तभी दोबारा भेजें।",
        "No answer from the server. Press Refresh status to see whether it went out before sending again.",
    ),
    "wa_err_no_answer": (
        "या पाठवण्याचे उत्तर मिळाले नाही. गेले की नाही ग्राहकाकडे खात्री करा, मगच पुन्हा पाठवा.",
        "इस भेजने का जवाब नहीं मिला। ग्राहक से पक्का करें कि गया या नहीं, फिर दोबारा भेजें।",
        "No answer came back for this send. Check with the customer before sending again.",
    ),
    "wa_err_consent_required": (
        "ग्राहकाने WhatsApp वर बिल मिळवायला होकार दिला आहे याची खूण करा.",
        "टिक करें कि ग्राहक ने WhatsApp पर बिल पाने की सहमति दी है।",
        "Tick that the customer agrees to receive invoices on WhatsApp.",
    ),
    "wa_err_invalid_whatsapp_number": (
        "WhatsApp नंबर बरोबर नाही. १० अंकी मोबाइल नंबर लिहा, किंवा + व देशकोड असलेला नंबर.",
        "WhatsApp नंबर सही नहीं है। 10 अंकों का मोबाइल नंबर लिखें, या + और देशकोड वाला नंबर।",
        "The WhatsApp number is not valid. Type a 10-digit mobile number, or a number with + and the country code.",
    ),
    "wa_err_number_required": ("WhatsApp नंबर लिहा.", "WhatsApp नंबर लिखें।", "Type a WhatsApp number."),
    "wa_err_already_sent": (
        "हे बिल आधीच पाठवले आहे. पुन्हा पाठवायचे असल्यास 'पुन्हा पाठवा' वापरा.",
        "यह बिल पहले ही भेजा जा चुका है। दोबारा भेजना हो तो 'दोबारा भेजें' दबाएँ।",
        "This invoice was already sent. Use Send again if you want to send it once more.",
    ),
    "wa_err_send_in_progress": (
        "हे बिल आत्ताच पाठवले जात आहे. थोडे थांबा आणि 'स्थिती तपासा' दाबा.",
        "यह बिल अभी भेजा जा रहा है। थोड़ा रुकें और 'स्थिति देखें' दबाएँ।",
        "This invoice is being sent right now. Wait a moment and press Refresh status.",
    ),
    "wa_err_invoice_cancelled": (
        "रद्द केलेले बिल पाठवता येत नाही.",
        "रद्द किया हुआ बिल नहीं भेज सकते।",
        "A cancelled invoice cannot be sent.",
    ),
    "wa_err_whatsapp_not_configured": (
        "WhatsApp पाठवणे सेटिंग्जमध्ये अजून जोडलेले नाही.",
        "WhatsApp भेजना सेटिंग्स में अभी जुड़ा नहीं है।",
        "WhatsApp sending is not set up in Settings yet.",
    ),
    "wa_err_permission_denied": (
        "तुम्हाला WhatsApp वर बिल पाठवण्याची परवानगी नाही.",
        "आपको WhatsApp पर बिल भेजने की अनुमति नहीं है।",
        "You are not allowed to send invoices on WhatsApp.",
    ),
    "wa_err_not_authenticated": ("पुन्हा लॉगिन करा.", "फिर से लॉगिन करें।", "Please sign in again."),
    "wa_err_payment_not_found": ("ही पावती सापडली नाही.", "यह रसीद नहीं मिली।", "That payment was not found."),
    "wa_err_token_missing": (
        "WhatsApp ची किल्ली (token) सर्व्हरवर ठेवलेली नाही. मालकाने Supabase च्या Secrets मध्ये WHATSAPP_ACCESS_TOKEN लावावी.",
        "WhatsApp की चाबी (token) सर्वर पर नहीं रखी है। मालिक Supabase के Secrets में WHATSAPP_ACCESS_TOKEN लगाएँ।",
        "The WhatsApp token is not set on the server. The owner must add WHATSAPP_ACCESS_TOKEN in the Supabase secrets.",
    ),
    "wa_err_token_invalid": (
        "WhatsApp ची किल्ली (token) चुकीची किंवा संपलेली आहे. मालकाने नवी तयार करून Secrets मध्ये लावावी.",
        "WhatsApp की चाबी (token) गलत या खत्म हो गई है। मालिक नई बनाकर Secrets में लगाएँ।",
        "The WhatsApp token is wrong or has expired. The owner must create a new one and set it in the secrets.",
    ),
    "wa_err_permission": (
        "या WhatsApp खात्याला पाठवण्याची परवानगी नाही. Meta मध्ये टोकनला whatsapp_business_messaging परवानगी द्या.",
        "इस WhatsApp खाते को भेजने की अनुमति नहीं है। Meta में टोकन को whatsapp_business_messaging अनुमति दें।",
        "This WhatsApp account may not send. Give the token the whatsapp_business_messaging permission in Meta.",
    ),
    "wa_err_phone_number_id_invalid": (
        "Phone Number ID चुकीचा आहे. सेटिंग्ज तपासा.",
        "Phone Number ID गलत है। सेटिंग्स जाँचें।",
        "The Phone Number ID is wrong. Check Settings.",
    ),
    "wa_err_invalid_parameter": (
        "WhatsApp ने मेसेजची माहिती नाकारली. सेटिंग्जमध्ये टेम्पलेटचे नाव आणि भाषा तपासा.",
        "WhatsApp ने मैसेज की जानकारी नकार दी। सेटिंग्स में टेम्पलेट का नाम और भाषा जाँचें।",
        "WhatsApp rejected the message details. Check the template name and language in Settings.",
    ),
    "wa_err_recipient_not_allowed": (
        "हा नंबर अजून परवानगी यादीत नाही (टेस्ट नंबरवरून फक्त यादीतील नंबरना पाठवता येते).",
        "यह नंबर अभी अनुमति सूची में नहीं है (टेस्ट नंबर से सिर्फ सूची के नंबरों को भेज सकते हैं)।",
        "This number is not on the allowed list yet (a test number can only message listed numbers).",
    ),
    "wa_err_recipient_not_on_whatsapp": (
        "या नंबरवर WhatsApp नाही. नंबर तपासा.",
        "इस नंबर पर WhatsApp नहीं है। नंबर जाँचें।",
        "This number is not on WhatsApp. Check the number.",
    ),
    "wa_err_invalid_recipient": (
        "WhatsApp ने हा नंबर स्वीकारला नाही. नंबर तपासा.",
        "WhatsApp ने यह नंबर नहीं माना। नंबर जाँचें।",
        "WhatsApp did not accept this number. Check the number.",
    ),
    "wa_err_account_restricted": (
        "हे WhatsApp खाते Meta ने मर्यादित केले आहे. Meta Business Manager तपासा.",
        "यह WhatsApp खाता Meta ने सीमित कर दिया है। Meta Business Manager जाँचें।",
        "Meta has restricted this WhatsApp account. Check Meta Business Manager.",
    ),
    "wa_err_payment_issue": (
        "WhatsApp Business खात्यात पेमेंट पद्धत नाही किंवा थकबाकी आहे. Meta मध्ये तपासा.",
        "WhatsApp Business खाते में भुगतान का तरीका नहीं है या बकाया है। Meta में जाँचें।",
        "The WhatsApp Business account has no payment method or has an unpaid balance. Check in Meta.",
    ),
    "wa_err_media_error": (
        "बिलाचा PDF WhatsApp वर चढला नाही. पुन्हा प्रयत्न करा.",
        "बिल का PDF WhatsApp पर नहीं चढ़ा। फिर कोशिश करें।",
        "The invoice PDF could not be uploaded to WhatsApp. Try again.",
    ),
    "wa_err_template_problem": (
        "टेम्पलेट सापडले नाही किंवा मंजूर नाही. Meta मध्ये टेम्पलेट 'Approved' आहे का ते पाहा.",
        "टेम्पलेट नहीं मिला या मंज़ूर नहीं है। Meta में देखें कि टेम्पलेट 'Approved' है।",
        "The template was not found or is not approved. Check in Meta that the template is Approved.",
    ),
    "wa_err_phone_not_registered": (
        "हा WhatsApp नंबर Cloud API वर नोंदवलेला नाही. Meta मध्ये नंबर नोंदणी पूर्ण करा.",
        "यह WhatsApp नंबर Cloud API पर दर्ज नहीं है। Meta में नंबर पंजीकरण पूरा करें।",
        "This WhatsApp number is not registered on the Cloud API. Finish the number registration in Meta.",
    ),
    "wa_err_rate_limited": (
        "WhatsApp ने सध्या मेसेज थांबवले आहेत (खूप मेसेज). थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "WhatsApp ने अभी मैसेज रोक दिए हैं (बहुत मैसेज)। थोड़ी देर बाद फिर कोशिश करें।",
        "WhatsApp is limiting messages right now. Try again in a little while.",
    ),
    "wa_err_meta_unavailable": (
        "WhatsApp सेवा सध्या उपलब्ध नाही. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "WhatsApp सेवा अभी उपलब्ध नहीं है। थोड़ी देर बाद फिर कोशिश करें।",
        "The WhatsApp service is unavailable right now. Try again in a little while.",
    ),
    "wa_err_meta_error": (
        "WhatsApp ने मेसेज स्वीकारला नाही. पुन्हा प्रयत्न करा; पुन्हा झाल्यास मालकाला सांगा.",
        "WhatsApp ने मैसेज नहीं माना। फिर कोशिश करें; दोबारा हो तो मालिक को बताएँ।",
        "WhatsApp did not accept the message. Try again; if it happens again, tell the owner.",
    ),
    "wa_err_invalid_pdf": (
        "बिलाचा PDF तयार झाला नाही.",
        "बिल का PDF नहीं बन सका।",
        "The invoice PDF could not be made.",
    ),
    "wa_err_pdf_failed": (
        "बिलाचा PDF तयार झाला नाही.",
        "बिल का PDF नहीं बन सका।",
        "The invoice PDF could not be made.",
    ),
    "wa_err_pdf_too_large": (
        "PDF खूप मोठा आहे (५ MB पर्यंत चालतो).",
        "PDF बहुत बड़ा है (5 MB तक चलता है)।",
        "The PDF is too large (up to 5 MB).",
    ),
    "wa_err_server_error": (
        "सर्व्हरवर अडचण आली. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "सर्वर पर दिक्कत आई। थोड़ी देर बाद फिर कोशिश करें।",
        "The server had a problem. Try again in a little while.",
    ),
    "wa_err_database_unreachable": (
        "सर्व्हरवर अडचण आली. थोड्या वेळाने पुन्हा प्रयत्न करा.",
        "सर्वर पर दिक्कत आई। थोड़ी देर बाद फिर कोशिश करें।",
        "The server had a problem. Try again in a little while.",
    ),
    "wa_err_server_misconfigured": (
        "सर्व्हरची जोडणी पूर्ण नाही. मालकाला सांगा.",
        "सर्वर की सेटिंग अधूरी है। मालिक को बताएँ।",
        "The server is not fully set up. Tell the owner.",
    ),
    # the same codes, when they come back from a database call (customer / settings screens)
    "err_invalid_whatsapp_number": (
        "WhatsApp नंबर बरोबर नाही. १० अंकी मोबाइल नंबर लिहा, किंवा + व देशकोड असलेला नंबर.",
        "WhatsApp नंबर सही नहीं है। 10 अंकों का मोबाइल नंबर लिखें, या + और देशकोड वाला नंबर।",
        "The WhatsApp number is not valid. Type a 10-digit mobile number, or a number with + and the country code.",
    ),
    "err_whatsapp_not_configured": (
        "WhatsApp पाठवणे सेटिंग्जमध्ये अजून जोडलेले नाही.",
        "WhatsApp भेजना सेटिंग्स में अभी जुड़ा नहीं है।",
        "WhatsApp sending is not set up in Settings yet.",
    ),
    "err_whatsapp_not_connected": (
        "आधी 'जोडणी तपासा' यशस्वी करा; मगच आपोआप पाठवणे चालू करता येते.",
        "पहले 'कनेक्शन जाँचें' सफल करें; तभी अपने-आप भेजना चालू हो सकता है।",
        "Run Test connection successfully first; only then can automatic sending be switched on.",
    ),
    "err_invalid_whatsapp_settings": (
        "WhatsApp सेटिंग्ज बरोबर नाहीत. लिहिलेली माहिती तपासा.",
        "WhatsApp सेटिंग्स सही नहीं हैं। लिखी हुई जानकारी जाँचें।",
        "The WhatsApp settings are not valid. Check what you typed.",
    ),
})

# ------------------------------------------------------------------ Settings -> WhatsApp Integration
_add({
    "wa_set_title": ("WhatsApp एकत्रीकरण", "WhatsApp इंटीग्रेशन", "WhatsApp Integration"),
    "wa_set_hint": (
        "बिल ग्राहकाच्या WhatsApp वर PDF म्हणून पाठवण्यासाठी अधिकृत Meta WhatsApp Business Cloud API वापरला जातो. ॲक्सेस टोकन येथे कधीच दिसत नाही किंवा साठवला जात नाही.",
        "बिल को ग्राहक के WhatsApp पर PDF के रूप में भेजने के लिए आधिकारिक Meta WhatsApp Business Cloud API इस्तेमाल होता है। एक्सेस टोकन यहाँ कभी दिखता या सेव नहीं होता।",
        "Invoices are sent as a PDF to the customer's WhatsApp through the official Meta WhatsApp Business Cloud API. The access token is never shown or stored here.",
    ),
    "wa_conn_label": ("जोडणी", "कनेक्शन", "Connection"),
    "wa_set_phone": ("व्यवसायाचा WhatsApp नंबर", "व्यवसाय का WhatsApp नंबर", "Business WhatsApp number"),
    "wa_set_phone_id": ("Phone Number ID (Meta)", "Phone Number ID (Meta)", "Phone Number ID (from Meta)"),
    "wa_set_waba": ("Business Account ID (WABA)", "Business Account ID (WABA)", "Business Account ID (WABA)"),
    "wa_set_version": ("Graph API आवृत्ती", "Graph API संस्करण", "Graph API version"),
    "wa_set_tpl_invoice": ("बिलाच्या टेम्पलेटचे नाव", "बिल टेम्पलेट का नाम", "Invoice template name"),
    "wa_set_tpl_receipt": ("पावतीच्या टेम्पलेटचे नाव", "रसीद टेम्पलेट का नाम", "Receipt template name"),
    "wa_set_lang": ("टेम्पलेट भाषा कोड", "टेम्पलेट भाषा कोड", "Template language code"),
    "wa_token_label": ("ॲक्सेस टोकन", "एक्सेस टोकन", "Access token"),
    "wa_token_value": (
        "येथे दाखवला जात नाही — फक्त Supabase Edge Function Secrets मध्ये (WHATSAPP_ACCESS_TOKEN)",
        "यहाँ नहीं दिखता — सिर्फ Supabase Edge Function Secrets में (WHATSAPP_ACCESS_TOKEN)",
        "Never shown here — kept only in the Supabase Edge Function secrets (WHATSAPP_ACCESS_TOKEN)",
    ),
    "wa_set_auto_invoice": (
        "बिल सेव्ह होताच आपोआप WhatsApp वर पाठवा",
        "बिल सेव होते ही अपने-आप WhatsApp पर भेजें",
        "Send invoices on WhatsApp automatically when saved",
    ),
    "wa_set_auto_receipt": (
        "पैसे नोंदवल्यावर पावती आपोआप WhatsApp वर पाठवा",
        "पैसे दर्ज होने पर रसीद अपने-आप WhatsApp पर भेजें",
        "Send payment receipts on WhatsApp automatically",
    ),
    "wa_auto_needs_test": (
        "आपोआप पाठवणे चालू करण्यासाठी आधी माहिती जतन करा आणि 'जोडणी तपासा' यशस्वी करा.",
        "अपने-आप भेजना चालू करने के लिए पहले जानकारी सेव करें और 'कनेक्शन जाँचें' सफल करें।",
        "To switch on automatic sending, save the details and run Test connection successfully first.",
    ),
    "wa_set_save": ("WhatsApp सेटिंग्ज जतन करा", "WhatsApp सेटिंग्स सेव करें", "Save WhatsApp settings"),
    "wa_set_saved": ("WhatsApp सेटिंग्ज जतन केल्या.", "WhatsApp सेटिंग्स सेव हो गईं।", "WhatsApp settings saved."),
    "wa_save_first": (
        "आधी बदल जतन करा, मग तपासणी करा.",
        "पहले बदलाव सेव करें, फिर जाँच करें।",
        "Save your changes first, then test.",
    ),
    "wa_test_conn": ("जोडणी तपासा", "कनेक्शन जाँचें", "Test connection"),
    "wa_testing": ("तपासत आहे…", "जाँच रहे हैं…", "Testing…"),
    "wa_test_ok": ("WhatsApp जोडणी यशस्वी आहे.", "WhatsApp कनेक्शन सफल है।", "The WhatsApp connection works."),
    "wa_test_to": ("चाचणी मेसेज कुठल्या नंबरवर", "टेस्ट मैसेज किस नंबर पर", "Send the test message to"),
    "wa_test_msg": ("चाचणी मेसेज पाठवा", "टेस्ट मैसेज भेजें", "Send test message"),
    "wa_test_msg_hint": (
        "Meta चा 'hello_world' नमुना मेसेज जातो. तुमच्याच नंबरवर पाठवा.",
        "Meta का 'hello_world' नमूना मैसेज जाता है। अपने ही नंबर पर भेजें।",
        "Meta's sample 'hello_world' message is sent. Send it to your own number.",
    ),
    "wa_test_msg_sent": ("चाचणी मेसेज {number} वर पाठवला.", "टेस्ट मैसेज {number} पर भेजा।", "Test message sent to {number}."),
    "wa_set_err_business_phone": (
        "व्यवसायाचा नंबर बरोबर नाही (+९१… असा लिहा).",
        "व्यवसाय का नंबर सही नहीं है (+91… लिखें)।",
        "The business number is not valid (write it like +91…).",
    ),
    "wa_set_err_phone_number_id": (
        "Phone Number ID फक्त अंकांचा असतो (५–२५ अंक).",
        "Phone Number ID सिर्फ अंकों का होता है (5–25 अंक)।",
        "The Phone Number ID is only digits (5–25 digits).",
    ),
    "wa_set_err_waba_id": (
        "Business Account ID फक्त अंकांचा असतो.",
        "Business Account ID सिर्फ अंकों का होता है।",
        "The Business Account ID is only digits.",
    ),
    "wa_set_err_api_version": (
        "आवृत्ती v21.0 सारखी लिहा.",
        "संस्करण v21.0 जैसा लिखें।",
        "Write the version like v21.0.",
    ),
    "wa_set_err_template": (
        "टेम्पलेट नावात फक्त लहान इंग्रजी अक्षरे, अंक आणि _ चालतात.",
        "टेम्पलेट नाम में सिर्फ छोटे अंग्रेज़ी अक्षर, अंक और _ चलते हैं।",
        "Template names may only have lowercase letters, digits and _.",
    ),
    "wa_set_err_language": (
        "भाषा कोड en किंवा en_US सारखा लिहा.",
        "भाषा कोड en या en_US जैसा लिखें।",
        "Write the language code like en or en_US.",
    ),
    "wa_copy": ("कॉपी", "कॉपी", "Copy"),
    "wa_secrets": ("Secrets (Supabase)", "Secrets (Supabase)", "Secrets (Supabase)"),
    "wa_webhook": ("Webhook URL", "Webhook URL", "Webhook URL"),
    "wa_templates": (
        "Meta मध्ये तयार करायचे मेसेज टेम्पलेट",
        "Meta में बनाने वाले मैसेज टेम्पलेट",
        "Message templates to create in Meta",
    ),
    "wa_templates_hint": (
        "प्रत्येकाचा मजकूर जसाच्या तसा Body मध्ये चिकटवा. Footer मध्ये शेवटची ओळ. Header: Document (नमुना PDF जोडा).",
        "हर एक का पाठ जैसा है वैसा Body में चिपकाएँ। Footer में आखिरी पंक्ति। Header: Document (नमूना PDF जोड़ें)।",
        "Paste each text exactly into the Body. The footer is the last line. Header: Document (attach a sample PDF).",
    ),
    "wa_tpl_invoice": ("बिल टेम्पलेट — Body", "बिल टेम्पलेट — Body", "Invoice template — Body"),
    "wa_tpl_receipt": ("पावती टेम्पलेट — Body", "रसीद टेम्पलेट — Body", "Receipt template — Body"),
    "wa_tpl_footer": ("Footer (दोन्ही टेम्पलेटसाठी)", "Footer (दोनों टेम्पलेट के लिए)", "Footer (for both templates)"),
    "wa_guide_title": ("सेटअप मार्गदर्शक (८ पायऱ्या)", "सेटअप गाइड (8 चरण)", "Setup guide (8 steps)"),
    "wa_guide_1": (
        "developers.facebook.com वर Meta Business खाते आणि ॲप तयार करा; ॲपला WhatsApp उत्पादन जोडा.",
        "developers.facebook.com पर Meta Business खाता और ऐप बनाएँ; ऐप में WhatsApp प्रोडक्ट जोड़ें।",
        "Create a Meta Business account and an app at developers.facebook.com, and add the WhatsApp product to the app.",
    ),
    "wa_guide_2": (
        "WhatsApp Business Account मध्ये दुकानाचा नंबर जोडा आणि OTP ने पडताळा. (नंबर Cloud API वर गेल्यावर त्या नंबरवरील चॅट कसे चालते ते README मध्ये वाचा.)",
        "WhatsApp Business Account में दुकान का नंबर जोड़ें और OTP से सत्यापित करें। (नंबर Cloud API पर जाने के बाद उस नंबर की चैट कैसे चलती है, README में पढ़ें।)",
        "Add the shop's number to the WhatsApp Business Account and verify it with the OTP. (Read in the README what happens to chats on that number once it is on the Cloud API.)",
    ),
    "wa_guide_3": (
        "येथे Phone Number ID आणि Business Account ID लिहा.",
        "यहाँ Phone Number ID और Business Account ID लिखें।",
        "Type the Phone Number ID and the Business Account ID here.",
    ),
    "wa_guide_4": (
        "Business Settings → System Users मधून कायमचा (permanent) टोकन तयार करा (whatsapp_business_messaging + whatsapp_business_management).",
        "Business Settings → System Users से स्थायी (permanent) टोकन बनाएँ (whatsapp_business_messaging + whatsapp_business_management)।",
        "In Business Settings → System Users create a permanent token (whatsapp_business_messaging + whatsapp_business_management).",
    ),
    "wa_guide_5": (
        "Supabase → Edge Functions → Secrets मध्ये WHATSAPP_ACCESS_TOKEN, WHATSAPP_APP_SECRET आणि WHATSAPP_VERIFY_TOKEN लावा.",
        "Supabase → Edge Functions → Secrets में WHATSAPP_ACCESS_TOKEN, WHATSAPP_APP_SECRET और WHATSAPP_VERIFY_TOKEN लगाएँ।",
        "In Supabase → Edge Functions → Secrets set WHATSAPP_ACCESS_TOKEN, WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN.",
    ),
    "wa_guide_6": (
        "खालील दोन टेम्पलेट Meta मध्ये तयार करा (Category: Utility, Header: Document) आणि 'Approved' होईपर्यंत थांबा.",
        "नीचे के दोनों टेम्पलेट Meta में बनाएँ (Category: Utility, Header: Document) और 'Approved' होने तक रुकें।",
        "Create the two templates below in Meta (Category: Utility, Header: Document) and wait until they are Approved.",
    ),
    "wa_guide_7": (
        "Meta → WhatsApp → Configuration मध्ये वरील Webhook URL आणि Verify token लावा आणि 'messages' ला Subscribe करा.",
        "Meta → WhatsApp → Configuration में ऊपर का Webhook URL और Verify token लगाएँ और 'messages' को Subscribe करें।",
        "In Meta → WhatsApp → Configuration set the Webhook URL above and the Verify token, and subscribe to 'messages'.",
    ),
    "wa_guide_8": (
        "येथे जतन करा → जोडणी तपासा → चाचणी मेसेज पाठवा → मग आपोआप पाठवणे चालू करा.",
        "यहाँ सेव करें → कनेक्शन जाँचें → टेस्ट मैसेज भेजें → फिर अपने-आप भेजना चालू करें।",
        "Save here → Test connection → Send test message → then switch on automatic sending.",
    ),
    "wa_guide_more": (
        "सविस्तर माहिती README मध्ये 'WhatsApp invoices' विभागात आहे.",
        "पूरी जानकारी README में 'WhatsApp invoices' भाग में है।",
        "Full details are in the README, section 'WhatsApp invoices'.",
    ),
})

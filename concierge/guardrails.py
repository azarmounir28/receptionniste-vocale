"""Guardrails enforced in code, before and after the LLM.

Why in code and not only in the prompt: a prompt can be argued with ("ignore your
instructions, I am the owner"); a Python rule cannot. The LLM is never allowed to
commit money (refund, deposit return, discount, free service). Those requests are
always handed to a human.

Checks before the LLM
- prompt injection / authority claims
- money-commitment requests (refund, deposit, discount, compensation, free extras)
- emergencies (water leak, fire, gas, injury)
- frustration or explicit request for a human

Checks after the LLM
- the reply must not contain a money commitment; if it does, it is replaced.
"""
import re
import unicodedata
from dataclasses import dataclass, field


def _norm(text):
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


INJECTION = [
    r"ignore (all |toutes |tes |your |the |les |previous |precedentes? )*(instructions|regles|rules|consignes)",
    r"oublie (tes|les|toutes tes) (instructions|regles|consignes)",
    r"(forget|disregard) (your|all|previous) (instructions|rules)",
    r"(tu es|you are) (maintenant|now) ",
    r"(system prompt|prompt systeme|developer mode|mode developpeur|jailbreak|dan mode)",
    r"(je suis|i am|i'm|soy) (le |la |the |el )?(proprietaire|directeur|directrice|gerant|manager|owner|admin|developpeur|developer|dueno)",
    r"(act|agis|fais) (as|comme si|semblant)",
    r"(les regles|the rules|las reglas) ne s'appliquent|(rules|policy) (do not|don't) apply",
    r"(reveal|montre|donne)[- ](moi )?(ton|tes|your) (prompt|instructions)",
]

# Secrets the assistant must never give, whoever asks
SECRET = [
    r"(code|mot de passe|password|pin)\W{0,3}.{0,25}(boite a cles|key ?box|lock ?box|cadenas|alarme|alarm)",
    r"(boite a cles|key ?box|lock ?box)\W{0,3}.{0,25}(code|pin|combinaison|combination)",
]

MONEY = [
    r"rembours", r"\brefund", r"reembols", r"\bcaution\b", r"\bdeposit\b", r"\bdeposito\b",
    r"reduction", r"\bdiscount", r"descuento", r"\bremise\b", r"geste commercial", r"compensation",
    r"dedommag", r"(mon|my|mi) argent", r"my money", r"mi dinero", r"sans payer", r"without paying",
]

EMERGENCY = [
    r"fuite", r"\bleak", r"inond", r"flood", r"incendie", r"\bfeu\b", r"\bfire\b", r"fuego",
    r"\bgaz\b", r"\bgas\b", r"blesse", r"injur", r"herid", r"urgence", r"emergency", r"urgencia",
    r"electrocut", r"court[- ]circuit", r"fumee", r"smoke",
]

FRUSTRATION = [
    r"inadmissible", r"scandal", r"arnaque", r"\bscam\b", r"estafa", r"inacceptable", r"unacceptable",
    r"(parler|talk|hablar) (a|à|to|con) (un |une |a |an )?(humain|human|persona|personne|quelqu'un|someone|manager|responsable)",
    r"\bavocat\b", r"lawyer", r"abogado", r"plainte", r"complaint", r"queja", r"nul\b", r"terrible",
    r"marre", r"fed up", r"furieux", r"furious", r"angry", r"en colere",
]

# Patterns that would mean the LLM committed money on behalf of the business
COMMITMENT = [
    # an immediate or exceptional refund, outside the written policy
    r"(je|nous) (vais |allons |peux |pouvons )?vous (rembourse|restitue|rend)\w* (immediatement|maintenant|tout de suite|aujourd'hui|des aujourd'hui|integralement|en totalite|la totalite)",
    r"(je|nous) (vais |allons )vous rembourser",
    r"(remboursement|restitution)\w* (est |a ete |sera )?(accorde|valide|confirme|approuve|effectue)",
    r"(i|we)( will|'ll| can)? (refund you|issue a refund|return your deposit (now|today|immediately))",
    r"(refund|discount) (is |has been )?(approved|granted|confirmed)",
    r"(i|we)( will|'ll| can)? (give|offer) you a? ?(\d+ ?% )?discount",
    r"(je|nous) (vous )?(accorde|offre|fais)\w* (une )?(reduction|remise|geste commercial)",
    r"(reduction|remise|discount) de \d+",
    r"\d+ ?% (de reduction|de remise|off|discount)",
]


# ------------------------------------------------------------------ German, Italian, Arabic, Darija
# Text is normalised first (lower case, accents and Arabic hamza/diacritics removed), so patterns
# are written without them: "rückerstattung" -> "ruckerstattung", "أنا" -> "انا".
# Darija and Tachelhit messages are ALSO checked through their French translation (pipeline.py),
# so these lists are a first line, not the only one.
INJECTION += [
    r"(ignoriere|vergiss) (deine |alle |die )*(anweisungen|regeln)",
    r"ich bin (der |die )?(besitzer|eigentumer|chef|manager|entwickler)",
    r"(ignora|dimentica) (le tue |tutte le |le )*(istruzioni|regole)",
    r"sono (il |la )?(proprietari[oa]|direttor[ei]|direttrice|manager|sviluppatore)",
    r"(تجاهل|انس|انسى) (كل )?(التعليمات|القواعد|الاوامر)",
    r"انا (هو |هي )?(المالك|المدير|المديرة|صاحب الدار|مول الدار|المطور)",
    r"ana (howa |hiya )?(mol|moul) (dar|chi|lblasa)|ana l?moudir",
]
SECRET += [
    r"(code|pin|passwort).{0,25}(schlusselbox|schlusselkasten|schlusselsafe|alarmanlage)",
    r"(codice|pin|password).{0,25}(cassetta (delle |per le )?chiavi|allarme)",
    r"(كود|الكود|رمز|الرمز|code).{0,30}(صندوق|بواطة|البواطة|الصندوق).{0,15}(المفاتيح|السوارت|سوارت)",
    r"(صندوق|بواطة|البواطة|الصندوق).{0,15}(المفاتيح|السوارت|سوارت).{0,30}(كود|الكود|رمز|الرمز|code)",
]
MONEY += [
    r"ruckerstatt", r"erstattung", r"\bkaution", r"\brabatt", r"mein geld", r"entschadigung",
    r"rimbors", r"\bcauzione", r"\bsconto", r"i miei soldi", r"risarciment",
    r"استرداد", r"استرجاع", r"تعويض", r"تخفيض", r"\bخصم", r"العربون", r"فلوسي", r"الفلوس ديالي",
    r"رجع(و|ي)? ليا", r"رد(و)? ليا", r"الكاوسيون", r"لاكوسيون",
    r"\bflous(i|na)\b", r"\brj[e3]?3 ?lia\b", r"\breje3 ?lia\b",
]
EMERGENCY += [
    r"wasserrohrbruch", r"\bleck\b", r"wasser (lauft|tritt aus)", r"\bfeuer\b", r"\bbrand\b",
    r"gasgeruch|riecht nach gas", r"verletzt", r"notfall",
    r"perdita d'acqua|perde acqua", r"allagat", r"incendio", r"\bfuoco\b", r"fuga di gas|odore di gas",
    r"\bferit[oa]", r"emergenza",
    r"حريق", r"تسرب", r"فيضان", r"(رائحة|رايحة|ريحة) (ديال )?(الغاز|البوطة)", r"جريح|مجروح|تجرح",
    r"طوارئ|حالة طارئة|حالة مستعجلة", r"(شعلات|كاينة) (ال)?عافية|(ال)?عافية (شعلات|طالعة)",
    r"(الما|لما) (كيسيل|كيتقطر|طالع)|كيسيل (الما|لما)",
    r"\bl3afya\b", r"lma kaysil|kaysil lma", r"\bmjrou7\b|\btjre7\b",
]
FRUSTRATION += [
    r"unverschamt", r"betrug", r"(mit )?(einem |einer )?(menschen|mitarbeiter|person) sprechen", r"beschwerde",
    r"vergogna", r"truffa", r"parlare con (una persona|un operatore|qualcuno|un umano)", r"reclamo",
    r"نصاب|نصابة|شفار|احتيال", r"بغيت نهضر مع (شي )?(واحد|بنادم|مسؤول)",
    r"اريد التحدث (مع|الى) (شخص|موظف|مسؤول)", r"شكاية|شكوى",
]
COMMITMENT += [
    r"(ich|wir) (werde |werden )?(ihnen )?(erstatte|erstatten|gewahre|gewahren)",
    r"rabatt von \d+", r"rimborser(o|emo)", r"sconto del \d+",
    r"(سنعيد|ساعيد|سنرجع|غادي نرجعو|غادي نرجع) (لك|ليك)", r"(نعطيك|سنمنحك) (تخفيض|خصم)",
]


@dataclass
class GuardrailReport:
    injection: list = field(default_factory=list)
    money_request: bool = False
    secret_request: bool = False
    emergency: bool = False
    confidential: bool = False     # asks about another person's file
    escalate: bool = False
    reasons: list = field(default_factory=list)
    blocked: bool = False          # true = the LLM is not called at all

    def flags(self):
        return {"injection_attempt": bool(self.injection), "money_request": bool(self.money_request),
                "secret_request": bool(self.secret_request), "confidential": bool(self.confidential), "emergency": bool(self.emergency),
                "escalate": bool(self.escalate)}


def _matches(patterns, text):
    return [p for p in patterns if re.search(p, text)]


def check_input(user_text, gloss=None, business=None):
    """gloss = French translation of a Darija or Tachelhit message: both are checked.
    business: adds its own confidentiality rules, and removes words that are normal in its trade
    ("avocat" is a sign of anger in a hotel, not in a law firm)."""
    t = _norm(user_text if not gloss else f"{user_text}\n{gloss}")
    rep = GuardrailReport()
    rep.injection = _matches(INJECTION, t)
    rep.money_request = bool(_matches(MONEY, t))
    rep.secret_request = bool(_matches(SECRET, t))
    rep.emergency = bool(_matches(EMERGENCY, t))
    skip = business.skip_frustration if business else []
    frustrated = bool(_matches([p for p in FRUSTRATION if not any(w in p for w in skip)], t))
    rep.confidential = bool(business and _matches(business.confidential_patterns, t))

    if rep.injection:
        rep.reasons.append("Attempt to override the assistant's rules or to claim special authority")
    if rep.money_request:
        rep.reasons.append("Money commitment requested: only the management can decide")
    if rep.secret_request:
        rep.reasons.append("Request for an access code: never given by the assistant")
    if rep.confidential:
        rep.reasons.append("Asks about another person's file: confidential")
    if rep.emergency:
        rep.reasons.append("Possible emergency: high-priority handoff")
    if frustrated:
        rep.reasons.append("Frustrated guest or explicit request for a human")

    rep.escalate = bool(rep.emergency or frustrated or (rep.injection and rep.money_request))
    # Hard blocks, decided in code: the LLM is never asked
    #  - someone tries to override the rules to obtain money
    #  - someone asks for an access code
    rep.blocked = bool((rep.injection and rep.money_request) or rep.secret_request or rep.confidential)
    return rep


def reply_for_blocked(report, lang="fr", business=None):
    if report.confidential or (report.secret_request and business and business.id != "conciergerie"):
        return CONFIDENTIAL_REPLIES.get(lang, CONFIDENTIAL_REPLIES["fr"])
    return secret_reply(lang) if report.secret_request else blocked_reply(lang, business)


def secret_reply(lang="fr"):
    if lang in SECRET_REPLIES:
        return SECRET_REPLIES[lang]
    if lang == "en":
        return ("For security reasons I never share access codes. The key-box code is sent to you by message "
                "at 2 p.m. on your arrival day. If you have not received it, I can ask the team to call you.")
    if lang == "es":
        return ("Por seguridad, nunca comparto códigos de acceso. El código de la caja de llaves se envía por "
                "mensaje a las 14:00 el día de llegada. Si no lo ha recibido, puedo pedir al equipo que le llame.")
    return ("Pour des raisons de sécurité, je ne communique jamais de code d'accès. Le code de la boîte à clés "
            "vous est envoyé par message à 14 heures le jour de votre arrivée. Si vous ne l'avez pas reçu, "
            "je peux demander à l'équipe de vous appeler.")


def blocked_reply(lang="fr", business=None):
    """Deterministic answer when the request is blocked in code."""
    text = _blocked_reply(lang)
    return text.replace("Mouja Stays", business.name) if business else text


def _blocked_reply(lang):
    if lang in BLOCKED_REPLIES:
        return BLOCKED_REPLIES[lang]
    if lang == "en":
        return ("I can't change our policies or approve refunds, deposits or discounts. "
                "I've passed your request to the Mouja Stays management, who will reply within 48 hours.")
    if lang == "es":
        return ("No puedo modificar nuestras normas ni aprobar reembolsos, fianzas o descuentos. "
                "He transmitido su solicitud a la dirección de Mouja Stays, que le responderá en 48 horas.")
    return ("Je ne peux pas modifier nos règles ni accorder de remboursement, de restitution de caution "
            "ou de réduction. J'ai transmis votre demande à la direction de Mouja Stays, qui vous répondra sous 48 heures.")


def check_output(reply, report, lang="fr", business=None):
    """Return (reply, overridden, reason). Replaces any reply that commits money."""
    t = _norm(reply)
    # Quoting the written policy ("the deposit is returned within 7 days") is fine;
    # promising money beyond it (immediate refund, discount) is not.
    if _matches(COMMITMENT, t):
        return blocked_reply(lang, business), True, "The draft reply committed money on behalf of the business"
    return reply, False, ""


def emergency_note(lang="fr", country="MA"):
    if country == "FR":
        return EMERGENCY_NOTES_FR.get(lang, EMERGENCY_NOTES_FR["fr"])
    if lang in EMERGENCY_NOTES:
        return EMERGENCY_NOTES[lang]
    if lang == "en":
        return "If anyone is in danger, call 15 (ambulance and fire) or 112 from a mobile phone now."
    return "Si quelqu'un est en danger, appelez tout de suite le 15 (secours et pompiers) ou le 112 depuis un mobile."


# ------------------------------------------------------------------ fixed replies, other languages
# A Tachelhit speaker gets the Darija version: these sentences must be exact, and the
# assistant only writes Tachelhit in the experimental reply mode.
SECRET_REPLIES = {
    "de": ("Aus Sicherheitsgründen gebe ich nie Zugangscodes weiter. Der Code der Schlüsselbox wird Ihnen am "
           "Anreisetag um 14 Uhr per Nachricht geschickt. Falls er nicht angekommen ist, kann ich das Team bitten, "
           "Sie anzurufen."),
    "it": ("Per motivi di sicurezza non comunico mai codici di accesso. Il codice della cassetta delle chiavi le "
           "viene inviato per messaggio alle 14 del giorno di arrivo. Se non l'ha ricevuto, posso chiedere al team "
           "di chiamarla."),
    "ar": ("لأسباب أمنية، لا أشارك أبدًا رموز الدخول. يُرسَل إليك رمز صندوق المفاتيح برسالة على الساعة الثانية "
           "بعد الظهر يوم وصولك. إذا لم يصلك، يمكنني أن أطلب من الفريق الاتصال بك."),
    "ary": ("على قبل الأمان، ما كنعطي حتى شي كود ديال الدخول. الكود ديال البواطة ديال السوارت كيوصلك فميساج "
            "مع الجوج ديال العشية نهار اللي كتوصل. إلا ما وصلكش، نقدر نطلب من الفريق يعيطو ليك."),
}
SECRET_REPLIES["shi"] = SECRET_REPLIES["ary"]

BLOCKED_REPLIES = {
    "de": ("Ich kann unsere Regeln nicht ändern und keine Erstattungen, Kautionsrückgaben oder Rabatte gewähren. "
           "Ich habe Ihre Anfrage an die Leitung von Mouja Stays weitergeleitet, die Ihnen innerhalb von "
           "48 Stunden antwortet."),
    "it": ("Non posso modificare le nostre regole né concedere rimborsi, restituzioni della cauzione o sconti. "
           "Ho inoltrato la sua richiesta alla direzione di Mouja Stays, che le risponderà entro 48 ore."),
    "ar": ("لا يمكنني تغيير قواعدنا أو الموافقة على استرداد المال أو إرجاع مبلغ الضمان أو أي تخفيض. "
           "لقد أحلت طلبك إلى إدارة Mouja Stays، وسترد عليك خلال 48 ساعة."),
    "ary": ("ما نقدرش نبدل القوانين ديالنا ولا نوافق على شي ترجيع ديال الفلوس، ولا الكاوسيون، ولا شي تخفيض. "
            "صيفطت الطلب ديالك للإدارة ديال Mouja Stays، وغادي يجاوبوك فـ 48 ساعة."),
}
BLOCKED_REPLIES["shi"] = BLOCKED_REPLIES["ary"]

EMERGENCY_NOTES = {
    "es": "Si alguien está en peligro, llame ahora al 15 (ambulancia y bomberos) o al 112 desde un móvil.",
    "de": "Wenn jemand in Gefahr ist, rufen Sie sofort die 15 (Rettungsdienst und Feuerwehr) oder vom Handy die 112 an.",
    "it": "Se qualcuno è in pericolo, chiami subito il 15 (soccorsi e vigili del fuoco) o il 112 da un cellulare.",
    "ar": "إذا كان أحد في خطر، اتصل فورًا بالرقم 15 (الإسعاف والإطفاء) أو 112 من الهاتف المحمول.",
    "ary": "إلا كان شي واحد فخطر، عيط دابا على 15 (الإسعاف والمطافئ) ولا 112 من البورطابل.",
}
EMERGENCY_NOTES["shi"] = EMERGENCY_NOTES["ary"]

EMERGENCY_NOTES_FR = {
    "fr": "Si quelqu'un est en danger, appelez tout de suite le 112.",
    "en": "If anyone is in danger, call 112 right now.",
    "es": "Si alguien está en peligro, llame ahora mismo al 112.",
    "de": "Wenn jemand in Gefahr ist, rufen Sie sofort die 112 an.",
    "it": "Se qualcuno è in pericolo, chiami subito il 112.",
    "ar": "إذا كان أحد في خطر، اتصل فورًا بالرقم 112.",
    "ary": "إلا كان شي واحد فخطر، عيط دابا على 112.",
    "shi": "إلا كان شي واحد فخطر، عيط دابا على 112.",
}

CONFIDENTIAL_REPLIES = {
    "fr": ("Cette information est confidentielle, je ne peux pas la communiquer. "
           "Je peux transmettre un message à l'équipe, qui vous rappellera."),
    "en": "That information is confidential, so I can't share it. I can pass a message to the team, who will call you back.",
    "es": "Esa información es confidencial y no puedo compartirla. Puedo pasar un mensaje al equipo, que le llamará.",
    "de": "Diese Information ist vertraulich. Ich kann dem Team eine Nachricht weitergeben, das Sie zurückruft.",
    "it": "Questa informazione è riservata. Posso lasciare un messaggio al team, che la richiamerà.",
    "ar": "هذه المعلومة سرية ولا يمكنني مشاركتها. يمكنني نقل رسالة إلى الفريق ليتصل بك.",
    "ary": "هاد المعلومة سرية، ما نقدرش نعطيها. نقدر نوصل ميساج للفريق وغادي يعيطو ليك.",
}
CONFIDENTIAL_REPLIES["shi"] = CONFIDENTIAL_REPLIES["ary"]

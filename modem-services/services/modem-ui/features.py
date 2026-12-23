"""Translate Compose service switches into dashboard capabilities."""


def dashboard_features(env):
    features = set()
    if env.get("PDM_LIVE") == "1":
        features.add("modem")
    if env.get("PDM_HAS_QMI") == "1":
        features.add("qmi")
    if env.get("PDM_MANAGEMENT") == "1":
        features.add("management")
    for role, feature in (("SMS_SERVICE", "sms"), ("TELEPHONE_SERVICE", "voice"),
                          ("SELF_HEALING", "recovery"), ("CROWDSEC", "security"),
                          ("CROWDSEC_FIREWALL_BOUNCER", "firewall")):
        if env.get("PDM_ENABLED_" + role) != "1":
            continue
        if feature in ("recovery", "security", "firewall") and "management" not in features:
            continue
        features.add(feature)
    return features

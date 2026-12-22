"""
cpsi_parser.py — Decodifica la risposta AT+CPSI? del SIMCom in dati strutturati.

Esempio sintetico (5G NSA):
  +CPSI: LTE,Online,001-01,0x0001,10000,42,EUTRAN-BAND7,3350,5,5,-123,-1040,-710,3
  +CPSI: NR5G_NSA,42,NR5G_BAND78,640000,-1130,-140,0,0,6

I valori di RSRP/RSRQ sono ×10 (interi): -1040 → -104.0 dBm. Il parser li
normalizza. NR5G in NSA ha meno campi di LTE (è la cella secondaria).
"""
import logging

log = logging.getLogger("modem.cpsi")


def _to_float_x10(v: str):
    """Converte un intero ×10 in float, o None se non numerico."""
    try:
        return int(v) / 10.0
    except (ValueError, TypeError):
        return None


def _to_int(v: str):
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


def parse_cpsi(raw: str) -> dict:
    """Decodifica LTE, NR5G_NSA e NR5G_SA secondo il formato SIM82xx."""
    result = {"lte": None, "nr5g": None, "raw": raw}

    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("+CPSI:"):
            continue
        fields = [f.strip() for f in line[len("+CPSI:"):].strip().split(",")]
        if not fields:
            continue
        rat = fields[0]

        if rat.startswith("LTE") and len(fields) >= 14:
            # LTE,<Operation>,<MCC-MNC>,<TAC>,<SCellID>,<PCellID>,<Band>,
            # <earfcn>,<dlbw>,<ulbw>,<RSRQ x10>,<RSRP x10>,<RSSI x10>,<RSSNR>
            result["lte"] = {
                "rat": "LTE", "status": fields[1], "operator": fields[2],
                "tac": fields[3], "cell_id": _to_int(fields[4]),
                "pci": _to_int(fields[5]), "band": fields[6],
                "earfcn": _to_int(fields[7]), "dl_bandwidth": _to_int(fields[8]),
                "ul_bandwidth": _to_int(fields[9]),
                "rsrq": _to_float_x10(fields[10]),
                "rsrp": _to_float_x10(fields[11]),
                "rssi": _to_float_x10(fields[12]),
                "sinr": _to_int(fields[13]),
            }
        elif rat == "NR5G_NSA" and len(fields) >= 7:
            # NR5G_NSA,<PCellID>,<Band>,<earfcn/ssb>,<RSRP x10>,<RSRQ x10>,
            # <SNR x10>[,<scs>,<NR_dl_bw>]
            result["nr5g"] = {
                "rat": rat, "pci": _to_int(fields[1]), "band": fields[2],
                "arfcn": _to_int(fields[3]), "rsrp": _to_float_x10(fields[4]),
                "rsrq": _to_float_x10(fields[5]), "sinr": _to_float_x10(fields[6]),
                "scs": _to_int(fields[7]) if len(fields) > 7 else None,
                "dl_bandwidth": _to_int(fields[8]) if len(fields) > 8 else None,
            }
        elif rat == "NR5G_SA" and len(fields) >= 11:
            # NR5G_SA,<Operation>,<MCC-MNC>,<TAC>,<SCellID>,<PCellID>,<Band>,
            # <earfcn>,<RSRP x10>,<RSRQ x10>,<SNR x10>
            result["nr5g"] = {
                "rat": rat, "status": fields[1], "operator": fields[2],
                "tac": fields[3], "cell_id": _to_int(fields[4]),
                "pci": _to_int(fields[5]), "band": fields[6],
                "arfcn": _to_int(fields[7]), "rsrp": _to_float_x10(fields[8]),
                "rsrq": _to_float_x10(fields[9]), "sinr": _to_float_x10(fields[10]),
            }

    return result

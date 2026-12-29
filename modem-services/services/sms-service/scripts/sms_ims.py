#!/usr/bin/env python3
"""Invio SMS IMS tramite qmi-proxy, senza cambi di rete o tentativi automatici.

WMS Set Domain Preference Config selects IMS; Raw Send omits SMS-on-IMS,
which this SDX55 firmware rejects when the IMS preference is selected.
This file is identical in modem-ui and sms-service.
"""
import argparse
import ctypes as C
import ctypes.util
import json
import re
import struct
import time


P = C.c_void_p
U = C.c_uint
ERROR = C.POINTER(P)
CALLBACK = C.CFUNCTYPE(None, P, P, P)
KEPT_CALLBACKS = []
IMS_SETTLE_SECONDS = 1.0


class GError(C.Structure):
    _fields_ = [("domain", U), ("code", C.c_int), ("message", C.c_char_p)]


class Qmi:
    def __init__(self):
        self.q = C.CDLL(ctypes.util.find_library("qmi-glib"))
        self.g = C.CDLL(ctypes.util.find_library("glib-2.0"))
        self.io = C.CDLL(ctypes.util.find_library("gio-2.0"))
        self.obj = C.CDLL(ctypes.util.find_library("gobject-2.0"))
        self.bind(self.g, "g_main_context_iteration", C.c_int, [P, C.c_int])
        self.bind(self.g, "g_error_free", None, [P])
        self.bind(self.io, "g_file_new_for_path", P, [C.c_char_p])
        self.bind(self.obj, "g_object_unref", None, [P])
        self.bind(self.q, "qmi_device_new", None, [P, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_new_finish", P, [P, ERROR])
        self.bind(self.q, "qmi_device_open", None, [P, U, U, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_open_finish", C.c_int, [P, P, ERROR])
        self.bind(self.q, "qmi_device_allocate_client", None, [P, C.c_int, C.c_ubyte, U, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_allocate_client_finish", P, [P, P, ERROR])
        self.bind(self.q, "qmi_client_get_cid", C.c_ubyte, [P])
        self.bind(self.q, "qmi_device_release_client", None, [P, P, U, U, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_release_client_finish", C.c_int, [P, P, ERROR])
        self.bind(self.q, "qmi_device_close_async", None, [P, U, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_close_finish", C.c_int, [P, P, ERROR])
        self.bind(self.q, "qmi_device_command_full", None, [P, P, P, U, P, CALLBACK, P])
        self.bind(self.q, "qmi_device_command_full_finish", P, [P, P, ERROR])
        self.bind(self.q, "qmi_message_new", P, [C.c_int, C.c_ubyte, C.c_ushort, C.c_ushort])
        self.bind(self.q, "qmi_message_add_raw_tlv", C.c_int, [P, C.c_ubyte, P, C.c_size_t, ERROR])
        self.bind(self.q, "qmi_message_get_raw_tlv", P, [P, C.c_ubyte, C.POINTER(C.c_ushort)])
        self.bind(self.q, "qmi_message_unref", None, [P])
        self.device = None
        self.client = None
        self.transaction = 1

    @staticmethod
    def bind(library, name, result, args):
        function = getattr(library, name)
        function.restype, function.argtypes = result, args

    def error(self, pointer):
        if pointer:
            value = C.cast(pointer, C.POINTER(GError)).contents
            message = value.message.decode(errors="replace")
            self.g.g_error_free(pointer)
            raise RuntimeError(message)

    def async_call(self, start, args, finish, prefix=(), timeout=20):
        completed = []

        @CALLBACK
        def callback(source, result, data):
            try:
                error = P()
                value = finish(*prefix, result, C.byref(error))
                self.error(error)
                completed.append((True, value))
            except Exception as exc:
                completed.append((False, exc))

        KEPT_CALLBACKS.append(callback)
        start(*args, None, callback, None)
        deadline = time.monotonic() + timeout
        while not completed:
            self.g.g_main_context_iteration(None, False)
            if time.monotonic() >= deadline:
                raise TimeoutError("QMI timeout; no automatic retry")
            time.sleep(0.005)
        success, value = completed[0]
        if not success:
            raise value
        return value

    def open(self, path):
        file = self.io.g_file_new_for_path(path.encode())
        try:
            self.device = self.async_call(self.q.qmi_device_new, [file], self.q.qmi_device_new_finish)
        finally:
            self.obj.g_object_unref(file)
        # Only PROXY; no sync, operating-mode changes or data-format changes.
        self.async_call(self.q.qmi_device_open, [self.device, 1 << 6, 10], self.q.qmi_device_open_finish, [self.device])
        # WMS service = 5; CID_NONE = 0, requesting a separate client.
        self.client = self.async_call(self.q.qmi_device_allocate_client, [self.device, 5, 0, 10], self.q.qmi_device_allocate_client_finish, [self.device])

    def tlv(self, message, tag):
        length = C.c_ushort()
        raw = self.q.qmi_message_get_raw_tlv(message, tag, C.byref(length))
        return C.string_at(raw, length.value) if raw else None

    def make_message(self, message_id, tlvs=()):
        message = self.q.qmi_message_new(5, self.q.qmi_client_get_cid(self.client), self.transaction, message_id)
        self.transaction += 1
        try:
            for tag, payload in tlvs:
                buffer = C.create_string_buffer(payload)
                error = P()
                added = self.q.qmi_message_add_raw_tlv(message, tag, buffer, len(payload), C.byref(error))
                self.error(error)
                if not added:
                    raise RuntimeError("Could not build QMI request")
            return message
        except Exception:
            self.q.qmi_message_unref(message)
            raise

    def execute(self, message, timeout=15):
        response = self.async_call(self.q.qmi_device_command_full, [self.device, message, None, timeout], self.q.qmi_device_command_full_finish, [self.device], timeout + 5)
        try:
            result = self.tlv(response, 2)
            if not result or len(result) != 4:
                raise RuntimeError("Missing QMI operation result")
            status, code = struct.unpack("<HH", result)
            fields = {tag: value.hex() for tag in (1, 0x10, 0x11, 0x12, 0x13) if (value := self.tlv(response, tag)) is not None}
            return {"accepted": status == 0, "qmi_error_code": code, "response_fields": fields}
        finally:
            self.q.qmi_message_unref(response)

    def close(self):
        if self.client:
            try:
                self.async_call(self.q.qmi_device_release_client, [self.device, self.client, 1, 5], self.q.qmi_device_release_client_finish, [self.device], 10)
            finally:
                self.obj.g_object_unref(self.client)
                self.client = None
        if self.device:
            try:
                self.async_call(self.q.qmi_device_close_async, [self.device, 5], self.q.qmi_device_close_finish, [self.device], 10)
            finally:
                self.obj.g_object_unref(self.device)
                self.device = None


import fcntl
import os
import secrets
from pathlib import Path

GSM_BASIC = (
    "@£$¥èéùìòÇ\nØø\rÅå"
    "Δ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ"
    ' !"#¤%&\'()*+,-./'
    "0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
    "¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM_CODES = {char: [index] for index, char in enumerate(GSM_BASIC) if index != 27}
GSM_CODES.update({char: [27, code] for char, code in {
    "\f": 10, "^": 20, "{": 40, "}": 41, "\\": 47,
    "[": 60, "~": 61, "]": 62, "|": 64, "€": 101,
}.items()})


def normalize_number(number):
    number = (number or "").strip()
    if not re.fullmatch(r"\+?[0-9]{3,15}", number):
        raise ValueError("Numero destinatario non valido")
    if number.startswith("00"):
        number = "+" + number[2:]
    return number


def _chunks(units, limit):
    chunks, current, used = [], [], 0
    for unit in units:
        if used + len(unit) > limit:
            chunks.append(current)
            current, used = [], 0
        current.extend(unit)
        used += len(unit)
    if current:
        chunks.append(current)
    return chunks


def _pack_septets(septets, header=b""):
    # A UDH takes a whole number of septets, including the padding bits.
    offset = ((len(header) * 8 + 6) // 7) * 7
    bits = int.from_bytes(header, "little")
    for index, value in enumerate(septets):
        bits |= value << (offset + 7 * index)
    size = (offset + 7 * len(septets) + 7) // 8
    return bits.to_bytes(size, "little"), offset // 7 + len(septets)


def build_pdus(number, text, reference=None):
    number = normalize_number(number)
    if not text or len(text) > 1600:
        raise ValueError("Testo vuoto o superiore a 1600 caratteri")
    international = number.startswith("+")
    digits = number.lstrip("+")
    padded = digits + ("F" if len(digits) % 2 else "")
    address = bytes(int(padded[i+1] + padded[i], 16) for i in range(0, len(padded), 2))
    use_gsm = all(char in GSM_CODES for char in text)
    if use_gsm:
        units = [GSM_CODES[char] for char in text]
        length = sum(map(len, units))
        chunks = _chunks(units, 160 if length <= 160 else 153)
        dcs = 0
    else:
        # Keep UTF-16 surrogate pairs together in concatenated messages.
        units = [list(char.encode("utf-16-be")) for char in text]
        length = sum(map(len, units))
        chunks = _chunks(units, 140 if length <= 140 else 134)
        dcs = 8
    multipart = len(chunks) > 1
    ref = secrets.randbelow(256) if reference is None else reference
    if not 0 <= ref <= 255 or len(chunks) > 255:
        raise ValueError("Riferimento o numero di parti SMS non valido")
    pdus = []
    for index, chunk in enumerate(chunks, 1):
        header = bytes([5, 0, 3, ref, len(chunks), index]) if multipart else b""
        if use_gsm:
            payload, udl = _pack_septets(chunk, header)
        else:
            payload = header + bytes(chunk)
            udl = len(payload)
        if len(payload) > 140:
            raise ValueError("Parte SMS troppo lunga")
        # SMSC default; SMS-SUBMIT, no validity period, optional UDH.
        pdus.append(bytes([0, 0x41 if multipart else 1, 0, len(digits), 0x91 if international else 0x81])
                    + address + bytes([0, dcs, udl]) + payload)
    return pdus


def _request(qmi, message_id, fields=(), timeout=15):
    message = qmi.make_message(message_id, fields)
    try:
        return qmi.execute(message, timeout)
    finally:
        qmi.q.qmi_message_unref(message)


def send_ims_sms(number, text, device, lock_file):
    pdus = build_pdus(number, text)
    Path(lock_file).parent.mkdir(parents=True, exist_ok=True)
    with open(lock_file, "a") as lock:
        deadline = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Un altro SMS è in invio; riprova dopo il completamento")
                time.sleep(0.05)
        from qmi_nodes import resolve
        device = resolve(device)
        counter_file = Path(lock_file).with_suffix('.mr')
        try:
            first_reference = int(counter_file.read_text(encoding='ascii')) % 256
        except (OSError,ValueError):
            first_reference = secrets.randbelow(256)
        counter_file.write_text(str((first_reference + len(pdus)) % 256),encoding='ascii')
        pdus = [pdu[:2] + bytes([(first_reference + index) % 256]) + pdu[3:]
                for index,pdu in enumerate(pdus)]
        references, warnings = [], []
        for index,pdu in enumerate(pdus,1):
            if index > 1:
                time.sleep(1)
            try:
                reference,cleanup_warnings = _send_part(pdu,resolve(device))
            except Exception as exc:
                raise RuntimeError(f"Invio interrotto alla parte {index}/{len(pdus)}; "
                                   f"parti già accettate: {len(references)}. "
                                   f"Nessun tentativo automatico: {exc}") from exc
            references.append(reference)
            warnings.extend(cleanup_warnings)
        return {"ok": True, "transport": "IMS", "parts": len(pdus), "message_ids": references,
                "warnings": warnings}


def _rejection_message(response):
    """Include only numeric delivery details, never SMS addresses or payloads."""
    code = response["qmi_error_code"]
    fields = response["response_fields"]
    details = [f"QMI {code}"]
    causes = fields.get(0x12, "")
    if len(causes) == 6:
        rp, tp = struct.unpack("<HB", bytes.fromhex(causes))
        details.extend((f"RP {rp}", f"TP {tp}"))
    failure = {"00": "errore temporaneo", "01": "errore permanente"}.get(fields.get(0x13))
    if failure:
        details.append(failure)
    return "SMS rifiutato (" + ", ".join(details) + ")"


def _send_part(pdu,device):
    # Each submission uses a fresh WMS client and the verified request
    # sequence, including restoration before releasing that client.
    qmi = Qmi()
    original = None
    restore_needed = False
    warnings = []
    try:
        qmi.open(device)
        preference = _request(qmi,0x51)
        value = preference['response_fields'].get(16)
        if not preference['accepted'] or value not in {'00','01'}:
            raise RuntimeError('Impossibile leggere la preferenza SMS su LTE')
        original = bytes.fromhex(value)
        restore_needed = value != '01'
        selected = _request(qmi,0x52,[(0x10,b"\x01")])
        verified = _request(qmi,0x51)
        confirmed = _request(qmi,0x51)
        if (not selected['accepted'] or not verified['accepted'] or not confirmed['accepted']
                or confirmed['response_fields'].get(16) != '01'):
            raise RuntimeError('Impossibile selezionare IMS per gli SMS')
        # The acknowledged preference precedes actual WMS registration.
        # Let the transport settle without sending a status query on this client.
        time.sleep(IMS_SETTLE_SECONDS)
        # SMS-on-IMS and transport-status queries are omitted; both caused
        # rejection on this firmware in controlled A/B tests.
        sent = _request(qmi,0x20,[(1,bytes([6])+struct.pack('<H',len(pdu))+pdu)],60)
        if not sent['accepted']:
            raise RuntimeError(_rejection_message(sent))
        raw = sent['response_fields'].get(1)
        reference = int.from_bytes(bytes.fromhex(raw),'little') if raw else None
    finally:
        # Cleanup failures must never encourage resending an accepted SMS.
        if restore_needed:
            try:
                restored = _request(qmi,0x52,[(0x10,original)])
                verified = _request(qmi,0x51)
                if not restored['accepted'] or verified['response_fields'].get(16) != original.hex():
                    warnings.append('Preferenza SMS su LTE non ripristinata')
            except Exception as exc:
                warnings.append(f'Ripristino preferenza SMS: {exc}')
        try:
            qmi.close()
        except Exception as exc:
            warnings.append(f'Rilascio client SMS: {exc}')
    return reference,warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default=os.environ.get("SMS_QMI_DEVICE", "/dev/cdc-wdm0"))
    parser.add_argument("--number", required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--lock-file", default=str(Path(os.environ.get("SMS_THREAD_DIR", os.environ.get("SMS_DIR", "/sms/threads"))) / ".send.lock"))
    parser.add_argument("--send", action="store_true", help="Invia realmente; senza questo flag prepara solo il messaggio")
    parser.add_argument("--plain", action="store_true")
    args = parser.parse_args()
    try:
        if args.send:
            result = send_ims_sms(args.number, args.text, args.device, args.lock_file)
        else:
            result = {"sending": False, "parts": len(build_pdus(args.number, args.text))}
        if args.plain:
            print(f"SMS inviato via IMS ({result['parts']} parti)" if args.send else f"SMS preparato ({result['parts']} parti)")
            for warning in result.get("warnings", []):
                print(warning, file=__import__("sys").stderr)
        else:
            print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        print(str(exc), file=__import__("sys").stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Minimal libqmi proxy client: voice service only, no data/radio operations."""
import argparse
import ctypes as C
import ctypes.util
import json
import logging
import re
import struct
import time
import subprocess
import os
import termios
import tty
import fcntl


P = C.c_void_p
U = C.c_uint
ERROR = C.POINTER(P)
CALLBACK = C.CFUNCTYPE(None, P, P, P)
KEPT_CALLBACKS = []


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
        self.bind(self.obj, "g_signal_connect_data", C.c_ulong, [P, C.c_char_p, CALLBACK, P, P, C.c_int])
        self.bind(self.obj, "g_signal_handler_disconnect", None, [P, C.c_ulong])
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
        self.bind(self.q, "qmi_message_get_service", C.c_int, [P])
        self.bind(self.q, "qmi_message_get_client_id", C.c_ubyte, [P])
        self.bind(self.q, "qmi_message_get_message_id", C.c_ushort, [P])
        self.device = None
        self.client = None
        self.transaction = 1
        self.ended_call_ids = set()
        self.speech = {}
        self.live_voice_ids = set()
        self._indication_handler = 0
        self._indication_callback = None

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
            finally:
                KEPT_CALLBACKS.remove(callback)

        KEPT_CALLBACKS.append(callback)
        try:
            start(*args, None, callback, None)
        except Exception:
            KEPT_CALLBACKS.remove(callback)
            raise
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
        # VOICE service = 9; separate client, no changes to data or radio configuration.
        self.client = self.async_call(self.q.qmi_device_allocate_client, [self.device, 9, 0, 10], self.q.qmi_device_allocate_client_finish, [self.device])

    def watch_call_status(self):
        """Receive network call releases even when the polled list is stale."""
        cid = self.q.qmi_client_get_cid(self.client)

        @CALLBACK
        def indication(_device, message, _data):
            try:
                if (self.q.qmi_message_get_service(message) == 9
                        and self.q.qmi_message_get_client_id(message) in (cid, 0xFF)):
                    event = self.q.qmi_message_get_message_id(message)
                    if event==0x002e:
                        self.record_call_status(self.tlv(message, 0x01))
                    elif event==0x0053:
                        self.record_codec(self.tlv(message,0x11),self.tlv(message,0x12),self.tlv(message,0x13))
            except Exception:
                logging.warning("Could not read a QMI call status indication")

        self._indication_callback = indication
        self._indication_handler = self.obj.g_signal_connect_data(
            self.device, b"indication", indication, None, None, 0,
        )
        if not self._indication_handler:
            raise RuntimeError("Voice indication callback registration failed")
        if not command(self, 0x0003, [(0x13, b"\x01")], timeout=2)["accepted"]:
            logging.warning("Voice indications unavailable; using call status polling")
        else:
            logging.info("QMI call status indications enabled")

        # QMI VOICE v02, speech events on our own voice client only.
        try:
            if not command(self,3,[(0x15,b'\x01')],timeout=2)['accepted']:
                logging.warning("Codec voce non disponibile")
        except (RuntimeError,TimeoutError):
            logging.warning("Lettura codec voce non disponibile")

    def record_codec(self, raw, freq, identity):
        if not raw or len(raw)>4:return
        if identity and len(identity)==1:
            key=identity[0]
        elif not identity and len(self.live_voice_ids)==1:
            key=next(iter(self.live_voice_ids))
        else:return
        code=int.from_bytes(raw,'little')
        if not code:
            self.speech.pop(key,None)
            return
        names={6:'AMR-NB',7:'AMR-WB',8:'GSM-EFR',9:'GSM-FR',10:'GSM-HR',
               17:'EVS-NB',18:'EVS-WB',19:'EVS-SWB',20:'EVS-FB'}
        rate=int.from_bytes(freq,'little') if freq and len(freq)==4 else None
        self.speech[key]={'network_codec':names.get(code,'QMI '+str(code)),
                          'encoder_rate':rate if rate in (8000,16000,24000,32000,48000) else None}

    def record_call_status(self, data):
        if not data or len(data) != 1 + 7 * data[0]:
            return
        self.live_voice_ids={data[i] for i in range(1,len(data),7) if data[i+1] not in (8,9)}
        for key in list(self.speech):
            if key not in self.live_voice_ids:self.speech.pop(key,None)
        for offset in range(1, len(data), 7):
            identity, state = data[offset:offset + 2]
            if state in (8, 9):
                if identity not in self.ended_call_ids:
                    logging.info("QMI call release received (state %s)", state)
                self.ended_call_ids.add(identity)
            elif state in (1, 2, 4, 5, 7):
                self.ended_call_ids.discard(identity)

    def tlv(self, message, tag):
        length = C.c_ushort()
        raw = self.q.qmi_message_get_raw_tlv(message, tag, C.byref(length))
        return C.string_at(raw, length.value) if raw else None

    def make_message(self, message_id, tlvs=()):
        message = self.q.qmi_message_new(9, self.q.qmi_client_get_cid(self.client), self.transaction, message_id)
        self.transaction = self.transaction % 65535 + 1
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
            fields = {tag: value.hex() for tag in range(1, 256) if (value := self.tlv(response, tag)) is not None}
            return {"accepted": status == 0, "qmi_error_code": code, "response_fields": fields}
        finally:
            self.q.qmi_message_unref(response)

    def close(self):
        if self._indication_handler:
            self.obj.g_signal_handler_disconnect(self.device, self._indication_handler)
            self._indication_handler = 0
            self._indication_callback = None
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



def command(qmi, message_id, tlvs=(), timeout=15):
    message = qmi.make_message(message_id, tlvs)
    try:
        return qmi.execute(message, timeout=timeout)
    finally:
        qmi.q.qmi_message_unref(message)


def call_info(qmi, timeout=15):
    result = command(qmi, 0x002f, timeout=timeout)
    if not result["accepted"]:
        raise RuntimeError("Voice status rejected: " + str(result["qmi_error_code"]))
    raw = bytes.fromhex(result["response_fields"].get(0x10, "00"))
    count = raw[0] if raw else 0
    if len(raw) != 1 + count * 7:
        raise RuntimeError("Unexpected voice status layout")
    names = ("id", "state", "type", "direction", "mode", "multiparty", "als")
    return [dict(zip(names, raw[1+i*7:8+i*7])) for i in range(count)]


def emit(event, value):
    print(json.dumps({"event": event, "value": value}), flush=True)

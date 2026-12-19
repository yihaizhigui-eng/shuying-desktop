# -*- coding: utf-8 -*-
"""Generate the ``a_bogus`` value used by Douyin web detail requests.

This is a dependency-free adaptation of F2's A-Bogus implementation:
https://github.com/Johnserf-Seed/f2/blob/7dab3e2ffffaa2535834d28fca99dbc2e89fa9d3/f2/utils/abogus.py

Original author: JohnserfSeed. Original and adapted code are licensed under
the Apache License 2.0. The adaptation replaces gmssl with Python's built-in
SM3 implementation and keeps only the GET-request path needed by ShuYing.
"""

from __future__ import annotations

import hashlib
import random
import time


_ALPHABETS = (
    "Dkdpgh2ZmsQB80/MfvV36XI1R45-WUAlEixNLwoqYTOPuzKFjJnry79HbGcaStCe",
    "ckdp1h4ZKsUB80/Mfvw36XIgR25+WQAlEi7NLboqYTOPuzmFjJnryx9HVGDaStCe",
)

_PERMUTATION = [
    121, 243, 55, 234, 103, 36, 47, 228, 30, 231, 106, 6, 115, 95, 78, 101,
    250, 207, 198, 50, 139, 227, 220, 105, 97, 143, 34, 28, 194, 215, 18, 100,
    159, 160, 43, 8, 169, 217, 180, 120, 247, 45, 90, 11, 27, 197, 46, 3, 84,
    72, 5, 68, 62, 56, 221, 75, 144, 79, 73, 161, 178, 81, 64, 187, 134, 117,
    186, 118, 16, 241, 130, 71, 89, 147, 122, 129, 65, 40, 88, 150, 110, 219,
    199, 255, 181, 254, 48, 4, 195, 248, 208, 32, 116, 167, 69, 201, 17, 124,
    125, 104, 96, 83, 80, 127, 236, 108, 154, 126, 204, 15, 20, 135, 112, 158,
    13, 1, 188, 164, 210, 237, 222, 98, 212, 77, 253, 42, 170, 202, 26, 22,
    29, 182, 251, 10, 173, 152, 58, 138, 54, 141, 185, 33, 157, 31, 252, 132,
    233, 235, 102, 196, 191, 223, 240, 148, 39, 123, 92, 82, 128, 109, 57, 24,
    38, 113, 209, 245, 2, 119, 153, 229, 189, 214, 230, 174, 232, 63, 52, 205,
    86, 140, 66, 175, 111, 171, 246, 133, 238, 193, 99, 60, 74, 91, 225, 51,
    76, 37, 145, 211, 166, 151, 213, 206, 0, 200, 244, 176, 218, 44, 184, 172,
    49, 216, 93, 168, 53, 21, 183, 41, 67, 85, 224, 155, 226, 242, 87, 177,
    146, 70, 190, 12, 162, 19, 137, 114, 25, 165, 163, 192, 23, 59, 9, 94,
    179, 107, 35, 7, 142, 131, 239, 203, 149, 136, 61, 249, 14, 156,
]

_SORT_INDEX = [
    18, 20, 52, 26, 30, 34, 58, 38, 40, 53, 42, 21, 27, 54, 55, 31, 35, 57,
    39, 41, 43, 22, 28, 32, 60, 36, 23, 29, 33, 37, 44, 45, 59, 46, 47, 48,
    49, 50, 24, 25, 65, 66, 70, 71,
]

_XOR_INDEX = [
    18, 20, 26, 30, 34, 38, 40, 42, 21, 27, 31, 35, 39, 41, 43, 22, 28, 32,
    36, 23, 29, 33, 37, 44, 45, 46, 47, 48, 49, 50, 24, 25, 52, 53, 54, 55,
    57, 58, 59, 60, 65, 66, 70, 71,
]


def generate_a_bogus(params: str, user_agent: str) -> str:
    """Return an A-Bogus signature for one ordered GET query string."""

    return _ABogus(user_agent=user_agent).generate(params)


def _sm3_array(value: str | list[int]) -> list[int]:
    raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
    return list(hashlib.new("sm3", raw).digest())


def _params_hash(value: str | list[int], add_salt: bool = True) -> list[int]:
    if isinstance(value, str) and add_salt:
        value += "cus"
    return _sm3_array(value)


def _rc4(key: bytes, plaintext: str) -> bytes:
    state = list(range(256))
    cursor = 0
    for index in range(256):
        cursor = (cursor + state[index] + key[index % len(key)]) % 256
        state[index], state[cursor] = state[cursor], state[index]

    left = right = 0
    ciphertext: list[int] = []
    for char in plaintext:
        left = (left + 1) % 256
        right = (right + state[left]) % 256
        state[left], state[right] = state[right], state[left]
        ciphertext.append(ord(char) ^ state[(state[left] + state[right]) % 256])
    return bytes(ciphertext)


def _base64_encode(value: str, alphabet_index: int) -> str:
    binary = "".join(f"{ord(char):08b}" for char in value)
    padding_length = (6 - len(binary) % 6) % 6
    binary += "0" * padding_length
    encoded = "".join(
        _ALPHABETS[alphabet_index][int(binary[index:index + 6], 2)]
        for index in range(0, len(binary), 6)
    )
    return encoded + "=" * (padding_length // 2)


def _abogus_encode(value: str) -> str:
    encoded: list[str] = []
    alphabet = _ALPHABETS[0]
    for index in range(0, len(value), 3):
        remaining = len(value) - index
        number = ord(value[index]) << 16
        if remaining >= 2:
            number |= ord(value[index + 1]) << 8
        if remaining >= 3:
            number |= ord(value[index + 2])
        encoded.append(alphabet[(number & 0xFC0000) >> 18])
        encoded.append(alphabet[(number & 0x03F000) >> 12])
        if remaining >= 2:
            encoded.append(alphabet[(number & 0x0FC0) >> 6])
        if remaining >= 3:
            encoded.append(alphabet[number & 0x3F])
    return "".join(encoded) + "=" * ((4 - len(encoded) % 4) % 4)


def _random_bytes() -> str:
    result: list[str] = []
    for _ in range(3):
        value = int(random.random() * 10000)
        result.extend(
            (
                chr(((value & 255) & 170) | 1),
                chr(((value & 255) & 85) | 2),
                chr(((value >> 8) & 170) | 5),
                chr(((value >> 8) & 85) | 40),
            )
        )
    return "".join(result)


def _browser_fingerprint() -> str:
    inner_width = random.randint(1024, 1920)
    inner_height = random.randint(768, 1080)
    outer_width = inner_width + random.randint(24, 32)
    outer_height = inner_height + random.randint(75, 90)
    screen_y = random.choice((0, 30))
    size_width = random.randint(1024, 1920)
    size_height = random.randint(768, 1080)
    avail_width = random.randint(1280, 1920)
    avail_height = random.randint(800, 1080)
    return (
        f"{inner_width}|{inner_height}|{outer_width}|{outer_height}|0|{screen_y}|"
        f"0|0|{size_width}|{size_height}|{avail_width}|{avail_height}|"
        f"{inner_width}|{inner_height}|24|24|Win32"
    )


class _ABogus:
    def __init__(self, user_agent: str):
        self.user_agent = user_agent
        self.browser_fp = _browser_fingerprint()
        self.permutation = list(_PERMUTATION)

    def _transform(self, values: list[int]) -> str:
        result: list[str] = []
        index_b = self.permutation[1]
        initial_value = 0
        value_e = 0
        for index, char_value in enumerate(values):
            if index == 0:
                initial_value = self.permutation[index_b]
                sum_initial = index_b + initial_value
                self.permutation[1] = initial_value
                self.permutation[index_b] = index_b
            else:
                sum_initial = initial_value + value_e

            value_f = self.permutation[sum_initial % len(self.permutation)]
            result.append(chr(char_value ^ value_f))

            value_e = self.permutation[(index + 2) % len(self.permutation)]
            sum_initial = (index_b + value_e) % len(self.permutation)
            initial_value = self.permutation[sum_initial]
            swap_index = (index + 2) % len(self.permutation)
            self.permutation[sum_initial] = self.permutation[swap_index]
            self.permutation[swap_index] = initial_value
            index_b = sum_initial
        return "".join(result)

    def generate(self, params: str) -> str:
        start_encryption = int(time.time() * 1000)
        params_hash = _params_hash(_params_hash(params))
        body_hash = _params_hash(_params_hash(""))
        encrypted_ua = _rc4(b"\x00\x01\x0E", self.user_agent)
        ua_hash = _params_hash(
            _base64_encode("".join(chr(value) for value in encrypted_ua), 1),
            add_salt=False,
        )
        end_encryption = int(time.time() * 1000)

        values: dict[int, int] = {
            8: 3,
            18: 44,
            20: (start_encryption >> 24) & 255,
            21: (start_encryption >> 16) & 255,
            22: (start_encryption >> 8) & 255,
            23: start_encryption & 255,
            24: int(start_encryption / 256**4),
            25: int(start_encryption / 256**5),
            26: 0,
            27: 0,
            28: 0,
            29: 0,
            30: 0,
            31: 1,
            32: 0,
            33: 0,
            34: 0,
            35: 0,
            36: 0,
            37: 14,
            38: params_hash[21],
            39: params_hash[22],
            40: body_hash[21],
            41: body_hash[22],
            42: ua_hash[23],
            43: ua_hash[24],
            44: (end_encryption >> 24) & 255,
            45: (end_encryption >> 16) & 255,
            46: (end_encryption >> 8) & 255,
            47: end_encryption & 255,
            48: 3,
            49: int(end_encryption / 256**4),
            50: int(end_encryption / 256**5),
            51: 0,
            52: 0,
            53: 0,
            54: 0,
            55: 0,
            56: 6383,
            57: 6383 & 255,
            58: (6383 >> 8) & 255,
            59: 0,
            60: 0,
            64: len(self.browser_fp),
            65: len(self.browser_fp),
            66: 0,
            69: 0,
            70: 0,
            71: 0,
        }

        sorted_values = [values.get(index, 0) for index in _SORT_INDEX]
        checksum = values.get(_XOR_INDEX[0], 0)
        for index in _XOR_INDEX[1:]:
            checksum ^= values.get(index, 0)
        sorted_values.extend(ord(char) for char in self.browser_fp)
        sorted_values.append(checksum)

        raw = _random_bytes() + self._transform(sorted_values)
        return _abogus_encode(raw)

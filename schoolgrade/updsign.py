# -*- coding: utf-8 -*-
"""Подпись выпусков (2.0): SHA-256 + Ed25519. Общий файл SchoolGrade и SchoolTest.

Как это работает:
  * при сборке (build.bat → tools/sign_release.py) для каждого архива выпуска считается SHA-256 и пишется файл
    SHA256SUMS.txt («<sha256>  <имя файла>» построчно); сам этот файл подписывается закрытым ключом Ed25519 автора —
    получается SHA256SUMS.sig (64 байта, base64). Оба файла выкладываются в выпуск на GitHub вместе с архивами;
  * программа при обновлении скачивает SHA256SUMS.txt и SHA256SUMS.sig, проверяет подпись открытым ключом,
    встроенным в программу при сборке (release_key.py), и сверяет SHA-256 скачанного архива. Если подписи нет,
    она не сходится или архив не совпадает с суммой — обновление НЕ ставится.

Ed25519 — по RFC 8032 (эталонная реализация на чистом Python, без сторонних библиотек; проверка занимает доли секунды).
"""
import base64
import hashlib

# ---------------------------------------------------------------- Ed25519 (RFC 8032, раздел 6)
_p = 2 ** 255 - 19
_q = 2 ** 252 + 27742317777372353535851937790883648493
_d = -121665 * pow(121666, _p - 2, _p) % _p
_SQRT_M1 = pow(2, (_p - 1) // 4, _p)


def _inv(x):
    return pow(x, _p - 2, _p)


def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _p
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _p
    C = 2 * P[3] * Q[3] * _d % _p
    D = 2 * P[2] * Q[2] % _p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F, G * H, F * G, E * H)


def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _equal(P, Q):
    return (P[0] * Q[2] - Q[0] * P[2]) % _p == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _p == 0


def _recover_x(y, sign):
    if y >= _p:
        return None
    x2 = (y * y - 1) * _inv(_d * y * y + 1)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_p + 3) // 8, _p)
    if (x * x - x2) % _p != 0:
        x = x * _SQRT_M1 % _p
    if (x * x - x2) % _p != 0:
        return None
    if (x & 1) != sign:
        x = _p - x
    return x


_gy = 4 * _inv(5) % _p
_gx = _recover_x(_gy, 0)
_G = (_gx, _gy, 1, _gx * _gy % _p)


def _compress(P):
    zinv = _inv(P[2])
    x, y = P[0] * zinv % _p, P[1] * zinv % _p
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _p)


def _hq(m):
    return int.from_bytes(hashlib.sha512(m).digest(), "little") % _q


def _expand(secret):
    if len(secret) != 32:
        raise ValueError("закрытый ключ — 32 байта")
    h = hashlib.sha512(secret).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(secret):
    a, _ = _expand(secret)
    return _compress(_mul(a, _G))


def sign(secret, msg):
    a, prefix = _expand(secret)
    A = _compress(_mul(a, _G))
    r = _hq(prefix + msg)
    Rs = _compress(_mul(r, _G))
    s = (r + _hq(Rs + A + msg) * a) % _q
    return Rs + int.to_bytes(s, 32, "little")


def verify(public, msg, signature):
    if len(public) != 32 or len(signature) != 64:
        return False
    A = _decompress(public)
    R = _decompress(signature[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _q:
        return False
    h = _hq(signature[:32] + public + msg)
    return _equal(_mul(s, _G), _add(R, _mul(h, A)))


# ---------------------------------------------------------------- файлы выпуска
SUMS = "SHA256SUMS.txt"
SIG = "SHA256SUMS.sig"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def make_sums(files):
    """files: [(имя, путь)] → текст SHA256SUMS.txt (байты)."""
    return "".join("%s  %s\n" % (sha256_file(p), n) for n, p in files).encode("utf-8")


def parse_sums(data):
    out = {}
    for line in data.decode("utf-8", "replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and len(parts[0]) == 64:
            out[parts[1].lstrip("*").strip()] = parts[0].lower()
    return out


class SignError(Exception):
    """Подпись выпуска не прошла проверку: ставить нельзя."""


def check_file(path, name, sums_data, sig_data, public_hex, github_digest=None):
    """Проверяет подпись SHA256SUMS и сумму файла. Ничего не возвращает; при любой проблеме — SignError."""
    if not public_hex:
        raise SignError("В этой сборке не задан ключ проверки подписи — автоматическое обновление недоступно. Скачайте новую версию вручную.")
    if not sums_data or not sig_data:
        raise SignError("В выпуске нет подписи (SHA256SUMS.txt и SHA256SUMS.sig). Обновление не установлено.")
    try:
        sig = base64.b64decode(sig_data.strip())
        pub = bytes.fromhex(public_hex)
    except (ValueError, TypeError):
        raise SignError("Подпись выпуска повреждена. Обновление не установлено.")
    if not verify(pub, sums_data, sig):
        raise SignError("Подпись выпуска не совпадает с ключом автора. Обновление не установлено.")
    want = parse_sums(sums_data).get(name)
    if not want:
        raise SignError("Архива %s нет в подписанном списке. Обновление не установлено." % name)
    got = sha256_file(path)
    if got != want:
        raise SignError("Контрольная сумма скачанного архива не совпадает с подписанной. Обновление не установлено.")
    if github_digest and github_digest.lower().replace("sha256:", "") != got:
        raise SignError("Контрольная сумма архива не совпадает с данными GitHub. Обновление не установлено.")

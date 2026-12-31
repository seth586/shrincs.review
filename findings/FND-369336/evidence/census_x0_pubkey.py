#!/usr/bin/env python3
"""Census of bip-schnorr-secp521r1/test-vectors.csv for public keys whose
encoded X coordinate is zero, plus mutant replays over the published corpus.

Self-contained: the decoder/verifier below is a stdlib transcription of the
pinned reference.py (blob f72163cf3874a793a030723451eb064e5e990e71, L102-141
and L287-303) at BitcoinWaystone/bips 4e6529a7e412.  The pinned file is read,
never imported or executed.

Run: python3 -I census_x0_pubkey.py test-vectors.csv
"""
import csv
import hashlib
import sys

p = 2**521 - 1
n = 0x1FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFA51868783BF2F966B7FCC0148F709A5D03BB5C9B8899C47AEBB6FB71E91386409
b = 0x51953EB9618E1C9A1F929A21A0B68540EEA2DA725B99B315F3B8B489918EF109E156193951EC7E937B1652C0BD3BB1BF073573DF883D2C34F1EF451FD46B503F00
G = (0xC6858E06B70404E9CD9E3ECB662395B4429C648139053FB521F828AF606B4D3DBAA14B5E77EFE75928FE1DC127A2FFA8DE3348B3C1856A429BF97E7E31C2E5BD66,
     0x11839296A789A3BC0045C8A5FB42C7D1BD998F54449579B446817AFBD17273E662C97EE72995EF42640C550B9013FAD0761353C7086A272C24088BE94769FD16650)


def tagged_hash(tag, msg):
    th = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(th + th + msg).digest()


def int_from_bytes(x):
    return int.from_bytes(x, 'big')


def int_to_bytes(x, length):
    return x.to_bytes(length, 'big')


def point_add(P1, P2):
    if P1 is None:
        return P2
    if P2 is None:
        return P1
    if (P1[0] == P2[0]) and (P1[1] != P2[1]):
        return None
    if P1 == P2:
        if P1[1] == 0:
            return None
        lam = ((3 * P1[0] * P1[0] - 3) * pow(2 * P1[1], -1, p)) % p
    else:
        lam = ((P2[1] - P1[1]) * pow(P2[0] - P1[0], -1, p)) % p
    x3 = (lam * lam - P1[0] - P2[0]) % p
    return (x3, (lam * (P1[0] - x3) - P1[1]) % p)


def point_mul(P, k):
    # LSB-first, exactly like reference.py L58-64 (add, then double)
    R = None
    for i in range(521):
        if (k >> i) & 1:
            R = point_add(R, P)
        P = point_add(P, P)
    return R


def point_to_bytes(P):
    return bytes([8 + 2 * (P[1] % 2) + (P[0] >> 520)]) + int_to_bytes(P[0] % 2**520, 65)


def scalar_to_bytes(s):
    return bytes([16 + 4 * (s >> 520)]) + int_to_bytes(s % 2**520, 65)


def sig_to_bytes(R, s):
    Rb = point_to_bytes(R)
    sb = scalar_to_bytes(s)
    return bytes([Rb[0] + sb[0]]) + Rb[1:] + sb[1:]


# ---- pinned decoder, verbatim semantics (reference.py L102-114) ----
def point_from_bytes(raw):
    assert len(raw) == 66
    h = raw[0]
    if h < 8 or h > 11:
        return None
    u = 2**520 * (h % 2) + int_from_bytes(raw[1:66])
    if u >= p:
        return None
    c = (pow(u, 3, p) - 3 * u + b) % p
    y = pow(c, (p + 1) // 4, p)
    if pow(y, 2, p) != c:
        return None
    return (u, y if y % 2 == (h // 2) % 2 else p - y)


def point_from_bytes_m1(raw):
    """Mutant M1: reject a public-key encoding whose X is zero at decode time
    (the secp256k1-port reflex: 'X = 0 is not a point here')."""
    P = point_from_bytes(raw)
    if P is not None and P[0] == 0:
        return None
    return P


INF = object()          # a point at infinity that is NOT the decode-failure value


def decode_x0_as_infinity_x(raw):
    """Mutant M2 decoder: a public-key encoding whose X is zero is read as the
    point at infinity (the convention some libraries use for all-zero or
    special point encodings, e.g. Go P521Point.SetBytes treating 0x00 as
    infinity).  Returns a point, INF, or None for a genuine decode failure."""
    h = raw[0]
    if h < 8 or h > 11:
        return None
    u = 2**520 * (h % 2) + int_from_bytes(raw[1:66])
    if u == 0:
        return INF
    return point_from_bytes(raw)


def _padd(A, B):
    if A is INF:
        return B
    if B is INF:
        return A
    return point_add(A, B)


def _pmul(Pt, k):
    if Pt is INF:
        return INF
    return point_mul(Pt, k)


def verify_x0_as_infinity(msg, pubkey, sig):
    """Mutant M2 verifier: identical to the pinned verifier except that an X = 0
    public key decodes to the point at infinity instead of a point on the curve."""
    if len(pubkey) != 66 or len(sig) != 131:
        return False
    P = decode_x0_as_infinity_x(pubkey)
    if P is None:
        return False
    R_s = sig_from_bytes(sig)
    if R_s is None:
        return False
    R, s = R_s
    e = int_from_bytes(tagged_hash("secp521r1-schnorr/challenge",
                                   point_to_bytes(R) + point_to_bytes(P if P is not INF else (0, 0)) + msg)) \
        if P is not INF else int_from_bytes(tagged_hash(
            "secp521r1-schnorr/challenge", point_to_bytes(R) + pubkey + msg))
    return _pmul(G, s) == _padd(R, _pmul(P, e))


def scalar_from_bytes_checked(raw):
    assert len(raw) == 66
    h = raw[0]
    if h != 16 and h != 20:
        return None
    s = 2**520 * ((h - 16) // 4) + int_from_bytes(raw[1:66])
    if s >= n:
        return None
    return s


def sig_from_bytes(raw, decode=point_from_bytes):
    assert len(raw) == 131
    h = raw[0]
    if h < 24 or h > 31:
        return None
    R = decode(bytes([h & 11]) + raw[1:66])
    s = scalar_from_bytes_checked(bytes([h & 20]) + raw[66:131])
    if R is None or s is None:
        return None
    return (R, s)


def schnorr_verify(msg, pubkey, sig, decode=point_from_bytes):
    if len(pubkey) != 66 or len(sig) != 131:
        return False
    P = decode(pubkey)
    if P is None:
        return False
    R_s = sig_from_bytes(sig, decode)
    if R_s is None:
        return False
    R, s = R_s
    e = int_from_bytes(tagged_hash("secp521r1-schnorr/challenge",
                                   point_to_bytes(R) + point_to_bytes(P) + msg))
    if point_mul(G, s) != point_add(R, point_mul(P, e)):
        return False
    return True


def main(path):
    rows = list(csv.DictReader(open(path)))
    print(f"rows read: {len(rows)}")
    print(f"columns: {list(rows[0])}")

    # --- X = 0 is a valid X coordinate on secp521r1 ---
    c0 = (pow(0, 3, p) - 3 * 0 + b) % p
    y0 = pow(c0, (p + 1) // 4, p)
    print(f"\n[ontology] x=0 on curve: y^2 == b -> {pow(y0,2,p)==c0}; "
          f"y(even-parity root) = {y0:0132X} (parity {y0%2})")
    for par in (0, 1):
        enc = bytes([8 + 2 * par]) + bytes(65)
        P = point_from_bytes(enc)
        print(f"[ontology] header 0x{enc[0]:02X} X=0 parity {par} decodes to "
              f"{'None' if P is None else ('(0, y) with y parity %d' % (P[1]%2))}")

    # --- census of the published corpus ---
    nz = 0
    zero_pk = []
    empty_pk = []
    zero_R = []
    results = {}
    for r in rows:
        pk = r['public key'].strip()
        sig = r['signature'].strip()
        res = r['verification result'].strip()
        results[r['index']] = res
        if not pk:
            empty_pk.append(r['index'])
            continue
        h = int(pk[:2], 16)
        u = int(pk[2:], 16) + ((h & 1) << 520)
        if u == 0:
            zero_pk.append((r['index'], r['comment']))
        nz += 1
        if sig:
            hs = int(sig[:2], 16)
            uR = int(sig[2:66], 16) + ((hs & 1) << 520)
            if uR == 0:
                zero_R.append((r['index'], sig[:2], r['comment']))
    print(f"\n[census] rows with a non-empty public key: {nz}")
    print(f"[census] rows whose public key encodes X == 0: {len(zero_pk)}  {zero_pk}")
    print(f"[census] rows with an empty public key (invalid-seckey rows): "
          f"{len(empty_pk)}  {empty_pk}")
    print(f"[census] rows whose signature encodes x(R) == 0: {len(zero_R)}")
    for i, h, cm in zero_R:
        print(f"          row {i} sig header 0x{h} :: {cm}")

    # --- control: does the transcription reproduce the published column? ---
    ok = bad = skip = 0
    for r in rows:
        res = r['verification result'].strip()
        if not res:
            skip += 1
            continue
        got = schnorr_verify(bytes.fromhex(r['message']), bytes.fromhex(r['public key']),
                             bytes.fromhex(r['signature']))
        exp = (res == 'TRUE')
        if got == exp:
            ok += 1
        else:
            bad += 1
            print(f"  MISMATCH row {r['index']}: expected {res} got {got} :: {r['comment'][:60]}")
    print(f"\n[control] rows reproduced: {ok}/{ok+bad} (skipped empty-result rows: {skip})")

    # --- mutant replays ---
    def run_m1(msg, pk, sig):
        return schnorr_verify(msg, pk, sig, point_from_bytes_m1)

    for name, fn in (("M1 reject X==0 public key", run_m1),
                     ("M2 X==0 read as point at infinity", verify_x0_as_infinity)):
        ok2 = bad2 = 0
        for r in rows:
            res = r['verification result'].strip()
            if not res:
                continue
            got = fn(bytes.fromhex(r['message']), bytes.fromhex(r['public key']),
                     bytes.fromhex(r['signature']))
            if got == (res == 'TRUE'):
                ok2 += 1
            else:
                bad2 += 1
        print(f"[mutant] {name}: reproduces {ok2}/{ok2+bad2} published results "
              f"({'SURVIVES' if bad2 == 0 else 'caught on %d rows' % bad2})")

    # --- a discriminating row the corpus does not contain ---
    k = 0x1F3D5B79876543210FEDCBA9876543210FEDCBA9876543210FEDCBA98765432AB
    R = point_mul(G, k)
    msg = b'\x00' * 32
    pk0 = bytes([8]) + bytes(65)            # X = 0, even-Y parity
    sig = sig_to_bytes(R, k % n)            # s = k, so s*G == R
    print("\n[construct] pubkey X=0 (even parity), s*G == R, random 32-byte message:")
    print(f"  pubkey       = {pk0.hex().upper()}")
    print(f"  signature    = {sig.hex().upper()}")
    print(f"  reference              -> {schnorr_verify(msg, pk0, sig)}")
    print(f"  M1 reject X==0 pubkey  -> {schnorr_verify(msg, pk0, sig, point_from_bytes_m1)}")
    print(f"  M2 X=0 read as infinity-> {verify_x0_as_infinity(msg, pk0, sig)}")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'test-vectors.csv')

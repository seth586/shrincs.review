#!/usr/bin/env python3
"""Re-derive point-test-vectors.csv coverage of the point decoder's reject branches.

Answers ASK-041840 (TASK-1008107) for FND-368477.

Everything here is a stdlib transcription of the pinned decoder
BitcoinWaystone/bips bip-schnorr-secp521r1/reference.py L102-114
(blob f72163cf3874a793a030723451eb064e5e990e71 at commit 4e6529a7e412a38498730c7822c78ea8332fe367).

The pinned reference and the pinned generator are NOT imported or executed; the
curve constants are typed out from the pinned file.  The only input read from the
pin is the CSV itself (blob 853f2742c462aac7bb69d3df2c5c1b12f9f0d480).
"""
import csv
import sys

P = 2**521 - 1
B = int(
    "0051953EB9618E1C9A1F929A21A0B68540EEA2DA725B99B315F3B8B489918EF1"
    "09E156193951EC7E937B1652C0BD3BB1BF073573DF883D2C34F1EF451FD46B503F00",
    16,
)


def decode(b, low="ref", high=True, up=True):
    """The pinned decoder, with individual reject branches switchable off.

    low="ref"  : h < 8 rejected (the reference)
    low="only0": only h == 0 rejected (a port that copied just the zero row)
    low="none" : the h < 8 test dropped entirely
    high=False : the h > 11 test dropped
    up=False   : the u >= p test dropped
    """
    h = b[0]
    if low == "ref":
        if h < 8:
            return None
    elif low == "only0":
        if h == 0:
            return None
    if high and h > 11:
        return None
    u = 2**520 * (h % 2) + int.from_bytes(b[1:66], "big")
    if up and u >= P:
        return None
    c = (pow(u, 3, P) - 3 * u + B) % P
    y = pow(c, (P + 1) // 4, P)
    if pow(y, 2, P) != c:
        return None
    return (u, y if y % 2 == (h // 2) % 2 else P - y)


def classify(b):
    h = b[0]
    if h < 8:
        return "header < 8 (bit 3 clear)"
    if h > 11:
        return "header > 11 (bit 2 set, or bit 4..7 set)"
    u = 2**520 * (h % 2) + int.from_bytes(b[1:66], "big")
    if u >= P:
        return "u >= p"
    c = (pow(u, 3, P) - 3 * u + B) % P
    if pow(c, (P + 1) // 4, P) ** 2 % P != c:
        return "u is not an X coordinate (c is a non-residue)"
    return "accept"


def main(csv_path):
    rows = list(csv.DictReader(open(csv_path)))
    print("point-test-vectors.csv rows:", len(rows))
    print()
    print("index  hdr   len   CSV outcome   reference reject reason")
    headers, reasons = {}, {}
    for r in rows:
        enc = bytes.fromhex(r["encoded point"])
        h = enc[0]
        headers.setdefault(h, []).append(int(r["index"]))
        exp = "accept" if r["X"] else "reject"
        got = classify(enc)
        reasons.setdefault(got, []).append(int(r["index"]))
        print(f"{r['index']:>5}  0x{h:02X}  {len(enc):>3}   {exp:<11}   {got}")
    print()
    print("distinct header bytes:", {f"0x{h:02X}": v for h, v in sorted(headers.items())})
    print("reject-reason census over the 13 rows:")
    for k, v in sorted(reasons.items()):
        print(f"   {k:<45} {v}")
    print()
    print("ASK-041840's four classes:")
    named = [
        ("header in 1..7", [h for h in headers if 1 <= h <= 7]),
        ("header in 12..15", [h for h in headers if 12 <= h <= 15]),
        ("header >= 16 (bit 4..7 set)", [h for h in headers if h >= 16]),
        ("X == p (rejected by u >= p)", reasons.get("u >= p", [])),
    ]
    for name, hits in named:
        print(f"   {name:<30} {'COVERED' if hits else 'ABSENT'}"
              f"   headers/rows: {['0x%02X' % h for h in hits] if name.startswith('header') else hits}")
    print(f"   {'header == 0':<30} 'COVERED'   rows: {reasons.get('header < 8 (bit 3 clear)')}")
    print()

    mutants = [
        ("M0 the reference decoder", dict()),
        ("M1 reject h == 0 only (accept 1..7)", dict(low="only0")),
        ("M2 drop the h > 11 upper bound", dict(high=False)),
        ("M3 drop the u >= p test", dict(up=False)),
        ("M4 drop both header bounds", dict(low="none", high=False)),
    ]
    print("mutant decoders replayed over the 13 published rows")
    print("(SURVIVES = every row still yields its published accept/reject):")
    for label, kw in mutants:
        failed = []
        for r in rows:
            enc = bytes.fromhex(r["encoded point"])
            if (decode(enc, **kw) is not None) != bool(r["X"]):
                failed.append(int(r["index"]))
        print(f"   {label:<38} {'SURVIVES the corpus' if not failed else 'caught by row(s) %s' % failed}")
    print()

    row0 = decode(bytes.fromhex(rows[0]["encoded point"]))
    row7 = decode(bytes.fromhex(rows[7]["encoded point"]))
    print("discriminating encodings the corpus does not carry")
    print("(reference rejects every one; the named mutant decodes it to a point a")
    print(" published row already carries, so nothing in the corpus notices):")
    cases = [
        ("0x01", 0),
        ("0x03", 0),
        ("0x05", 2**520 - 2),
        ("0x07", 2**520 - 2),
        ("0x0C", 0),
        ("0x0D", 0),
        ("0x0E", 0),
        ("0x10", 0),
        ("0x11", 0),
        ("0x20", 0),
        ("0xFF", 0),
    ]
    for hx, x in cases:
        h = int(hx, 16)
        enc = bytes([h]) + x.to_bytes(65, "big")
        ref = classify(enc)
        loose = decode(enc, low="none", high=False)
        tag = ""
        if loose == row0:
            tag = " == row 0's point"
        elif loose == row7:
            tag = " == row 7's point"
        print(f"   0x{h:02X} || X = {x:<3}  reference: {ref:<44} "
              f"unbounded mutant: u = {loose[0]} parity {'even' if loose[1] % 2 == 0 else 'odd'}{tag}")
    print()
    xp = P - 2**520
    for h in (0x09, 0x0B):
        enc = bytes([h]) + xp.to_bytes(65, "big")
        u = 2**520 * (h % 2) + xp
        print(f"   X = p case as published: 0x{h:02X} || (p - 2^520) -> u = {u}, "
              f"u == p is {u == P}, reference: {classify(enc)}")
    print()
    print("Legendre(b/p) == 1:", pow(B, (P - 1) // 2, P) == 1,
          "(so dropping the u >= p test makes rows 3/4 decode to (0, y) instead of rejecting)")


if __name__ == "__main__":
    main(sys.argv[1])

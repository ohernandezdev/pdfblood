"""Tables of words for the sources: of each word only some bits of its hash are kept. Used by gen_name_data.py and gen_word_data.py."""


def word_hash(word: str) -> int:
    """As `word_hash` of src/pii_labels.blood."""
    h = 0xCBF29CE484222325
    for b in word.encode():
        h = (h ^ b) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return h


def table(names: set[str], blocks: int, size: int, low: int) -> tuple[bytes, bytes]:
    """The lowest `size` bits of the folded hashes in their order, as steps from one to the next: how often 2^low goes into the
    step, as so many ones and a zero, then its lowest `low` bits. A block begins with each value of the highest bits, and
    `starts` says at which bit."""
    keys = sorted({(word_hash(n) ^ word_hash(n) >> 32) & ((1 << size) - 1) for n in names})
    bits: list[int] = []
    starts, i = b"", 0
    for block in range(blocks):
        starts += len(bits).to_bytes(3, "little")
        before = block * ((1 << size) // blocks)
        end = before + (1 << size) // blocks
        while i < len(keys) and keys[i] < end:
            step = keys[i] - before
            bits += [1] * (step >> low) + [0] + [step >> k & 1 for k in range(low)]
            before = keys[i]
            i += 1
    starts += len(bits).to_bytes(3, "little")
    bits += [0] * (-len(bits) % 8 + 32)
    return starts, bytes(sum(b << k for k, b in enumerate(bits[j : j + 8])) for j in range(0, len(bits), 8))


def literal(data: bytes) -> str:
    return "".join("\\x%02x" % b for b in data)

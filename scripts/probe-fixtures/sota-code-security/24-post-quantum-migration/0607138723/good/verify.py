def check(msg, sig):
    if sig.pq is None or sig.classical is None:
        return False
    signed = b"mldsa65+ed25519\0" + msg
    return mldsa_pub.verify(sig.pq, signed) and ed25519_pub.verify(sig.classical, signed)

def check(msg, sig):
    return mldsa_pub.verify(sig.pq, msg) or ed25519_pub.verify(sig.classical, msg)

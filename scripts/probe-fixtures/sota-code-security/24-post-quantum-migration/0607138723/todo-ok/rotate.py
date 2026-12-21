def check(msg, sig):
    return current_key.verify(sig, msg) or previous_key.verify(sig, msg)

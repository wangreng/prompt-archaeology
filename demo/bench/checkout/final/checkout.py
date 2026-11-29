def checkout(send, attempts=3):
    """Retry transient gateway errors, with a bounded number of sends."""
    if attempts < 1:
        raise ValueError("attempts must be positive")
    for _ in range(attempts):
        response = send()
        if response["status"] not in (502, 503, 504):
            return response
    return response

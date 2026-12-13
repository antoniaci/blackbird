import hashlib


def processInput(input, operation, config):
    if operation == "hash-sha256":
        # Email hash lookups such as Gravatar's hash the trimmed, lowercased
        # address, so a hash of any other form of it never matches.
        email_bytes = input.strip().lower().encode("utf-8")
        retValue = hashlib.sha256(email_bytes).hexdigest()
        return retValue
    else:
        config.console.print(f" Invalid operation {input} [{operation}]")

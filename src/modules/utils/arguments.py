import argparse


# argparse type for options that only make sense above zero: a semaphore of 0
# never lets a request through, and aiohttp treats a timeout <= 0 as no timeout
def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a positive integer, got {value!r}")
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be a positive integer, got {number}")
    return number

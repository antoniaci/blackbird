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


# argparse type for a username or email: an empty target would be searched as
# the site's root page, and it breaks the export file names
def non_empty_str(value):
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("must not be empty")
    return value

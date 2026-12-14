import os


def isFile(fileName):
    return os.path.isfile(fileName)


def getLinesFromFile(fileName):
    try:
        with open(fileName) as f:
            lines = f.read().splitlines()
            # Skip blank lines and surrounding whitespace in target files
            return [line.strip() for line in lines if line.strip()]
    except:
        return False

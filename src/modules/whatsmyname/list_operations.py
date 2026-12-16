import os
import sys
import json

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))


from utils.http_client import do_sync_request
from utils.hash import hashJSON
from utils.log import logError


OVERRIDES_PATH = os.path.join(os.getcwd(), "data", "site_overrides.json")


def loadOverrides():
    if os.path.isfile(OVERRIDES_PATH):
        with open(OVERRIDES_PATH, "r", encoding="UTF-8") as f:
            return json.load(f)
    return {}


def applyOverrides(sites, overrides):
    for site in sites:
        if site["name"] in overrides:
            site.update(overrides[site["name"]])
    return sites


# Read list file and return content
def readList(option, config):
    if option == "username":
        with open(config.USERNAME_LIST_PATH, "r", encoding="UTF-8") as f:
            data = json.load(f)
        overrides = loadOverrides()
        if overrides:
            data["sites"] = applyOverrides(data["sites"], overrides)
        return data
    elif option == "email":
        with open(config.EMAIL_LIST_PATH, "r", encoding="UTF-8") as f:
            data = json.load(f)
        return data
    elif option == "metadata":
        with open(config.USERNAME_METADATA_LIST_PATH, "r", encoding="UTF-8") as f:
            data = json.load(f)
        return data
    else:
        return False


def isValidList(data):
    return isinstance(data, dict) and isinstance(data.get("sites"), list)


# Fetch the remote list and check it in memory. Returns the list, or None when
# the request failed or the server sent something that is not a site list (an
# error page, a rate-limit message, a captive portal).
def fetchRemoteList(config):
    response = do_sync_request("GET", config.USERNAME_LIST_URL, config, verify=True)
    if response is None or response.status_code != 200:
        return None
    try:
        data = response.json()
    except ValueError as e:
        logError(e, "Remote site list is not valid JSON", config)
        return None
    return data if isValidList(data) else None


# Replace the local list in one step: the new list is written to a temporary
# file next to it and renamed over it, so a failed download or write never
# leaves a truncated list behind.
def writeList(data, config):
    import tempfile

    path = config.USERNAME_LIST_PATH
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    mode = os.stat(path).st_mode & 0o777 if os.path.isfile(path) else 0o644
    fd, tmpPath = tempfile.mkstemp(dir=directory, prefix=".wmn-data-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="UTF-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        os.chmod(tmpPath, mode)
        os.replace(tmpPath, path)
    except BaseException:
        if os.path.exists(tmpPath):
            os.remove(tmpPath)
        raise


# Download .JSON file list from defined URL. Returns True when the list was written.
def downloadList(config, data=None):
    if data is None:
        data = fetchRemoteList(config)
    if data is None:
        return False
    try:
        writeList(data, config)
    except OSError as e:
        logError(e, "Coudn't save the site list", config)
        return False
    return True


# Check for changes in remote list. Returns True when a usable local list
# exists afterwards.
def checkUpdates(config):
    localData = None
    if os.path.isfile(config.USERNAME_LIST_PATH):
        config.console.print(":counterclockwise_arrows_button: Checking for updates...")
        try:
            localData = readList("username", config)
            if not isValidList(localData):
                localData = None
        except Exception as e:
            config.console.print(":police_car_light: Coudn't read local list")
            config.console.print(":down_arrow: Downloading site list")
            logError(e, f"Coudn't read local list", config)
    else:
        config.console.print(":globe_with_meridians: Downloading site list")

    remoteData = fetchRemoteList(config)
    if remoteData is None:
        if localData is not None:
            config.console.print(
                ":warning:  Couldn't check for updates, using the local list"
            )
            return True
        config.console.print(":x: Couldn't download the site list")
        return False

    if localData is not None and hashJSON(localData) == hashJSON(remoteData):
        config.console.print("✔️  Sites List is up to date")
        return True
    if localData is not None:
        config.console.print(":counterclockwise_arrows_button: Updating...")
    return downloadList(config, remoteData) or localData is not None

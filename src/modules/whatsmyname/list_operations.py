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


# Download .JSON file list from defined URL
def downloadList(config):
    response = do_sync_request("GET", config.USERNAME_LIST_URL, config)
    with open(config.USERNAME_LIST_PATH, "w", encoding="UTF-8") as f:
        json.dump(response.json(), f, indent=4, ensure_ascii=False)


# Check for changes in remote list
def checkUpdates(config):
    if os.path.isfile(config.USERNAME_LIST_PATH):
        config.console.print(":counterclockwise_arrows_button: Checking for updates...")
        try:
            data = readList("username", config)
            currentListHash = hashJSON(data)
            response = do_sync_request("GET", config.USERNAME_LIST_URL, config)
            remoteListHash = hashJSON(response.json())
            if currentListHash != remoteListHash:
                config.console.print(":counterclockwise_arrows_button: Updating...")
                downloadList(config)
            else:
                config.console.print("✔️  Sites List is up to date")
        except Exception as e:
            config.console.print(":police_car_light: Coudn't read local list")
            config.console.print(":down_arrow: Downloading site list")
            logError(e, f"Coudn't read local list", config)
            downloadList(config)
    else:
        config.console.print(":globe_with_meridians: Downloading site list")
        downloadList(config)

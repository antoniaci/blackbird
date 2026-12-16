import os
import sys
import json

sys.path.append(os.path.join(os.path.dirname(__file__), "..", ""))

from utils.log import logError


# Dump HTML data to a .html file
def dumpContent(path, site, response, config):

    siteName = site["name"].replace(" ", "_")
    contentType = response["headers"].get("Content-Type", "")
    extension = "txt"

    if "application/json" in contentType:
        extension = "json"
    elif "text/html" in contentType:
        extension = "html"

    fileName = f"{siteName}.{extension}"
    path = os.path.join(path, fileName)

    try:
        # Always write the body exactly as the server sent it: it is a str
        # whatever the parsed JSON is (false, null, 0, [] or {}).
        with open(path, "w", encoding="utf-8") as file:
            file.write(response["content"])
        return True
    except Exception as e:
        logError(e, f"Coudn't DUMP data to HTML file!", config)
        return False

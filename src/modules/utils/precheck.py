import logging
import sys
import os

from rich.markup import escape

sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
)

from ..utils.http_client import do_sync_request
from ..utils.log import logError


# Run a site's pre-check request (for example to get a CSRF cookie) and put
# the value it returns into a copy of the site's headers. Returns None when the
# pre-check fails, so the site is reported as an error instead of being sent a
# request without the values it needs.
def perform_pre_check(precheck_params, headers, config):
    try:
        method = precheck_params["method"]
        url = precheck_params["endpoint"]
        data = precheck_params["data"]
        precheck_headers = precheck_params["headers"]
        response = do_sync_request(method, url, config, data, precheck_headers)
        if response is None:
            return None
        headers = dict(headers or {})
        if precheck_params["type"] == "cookie":
            cookie_name = precheck_params["cookie_name"]
            cookie_value = response.cookies.get(precheck_params["cookie_name"])
            if not cookie_value:
                message = f"Pre-check did not return the {cookie_name} cookie"
                logging.warning(message)
                if config.verbose:
                    config.console.print(f"  ❌ {escape(message)}")
                return None
            if config.verbose:
                config.console.print(
                    f"🔑 Acquired cookie {escape(cookie_name)}: {escape(cookie_value)}"
                )
            for header in headers:
                headers[header] = headers[header].replace(
                    "{" + cookie_name + "_value}", cookie_value
                )

        return headers
    except Exception as e:
        logError(e, "Pre-check request failed", config)
        return None

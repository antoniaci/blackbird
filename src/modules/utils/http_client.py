import requests
import sys
import os
import chardet
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

sys.path.append(os.path.join(os.path.dirname(__file__), "."))

from log import logError

requests.packages.urllib3.disable_warnings()


# Perform a Sync Request and return response details. Pass verify=True for
# requests whose response is trusted or that carry credentials (the site list,
# the AI API, the Instagram session); checks against sites keep verify=False.
def do_sync_request(
    method, url, config, data=None, customHeaders=None, cookies=None, verify=False
):
    headers = {"User-Agent": config.userAgent}
    if customHeaders:
        headers.update(customHeaders)
    # Only set proxies parameter if actually needed to avoid performance overhead
    request_kwargs = {
        "method": method,
        "url": url,
        "timeout": config.timeout,
        "verify": verify,
        "headers": headers,
        "data": data,
        "cookies": cookies,
    }
    
    # Only add proxies parameter if a proxy is actually configured
    if config.proxy:
        request_kwargs["proxies"] = {"http": config.proxy, "https": config.proxy}
    try:
        response = requests.request(**request_kwargs)
        if config.verbose:
            config.console.print(
                f"  🆗 Sync HTTP Request completed [{method} - {response.status_code}] {url}"
            )
        return response
    except Exception as e:
        if config.verbose:
            config.console.print(f"  ❌ Error in Sync HTTP Request [{method}] {url}")
        logError(e, f"Error in Sync HTTP Request [{method}] {url}", config)
        return None


# Proxy for an async request: --proxy, or else the proxy environment variables
# (HTTP_PROXY, HTTPS_PROXY and NO_PROXY), which requests already uses for the
# sync requests. aiohttp's trust_env would do the same but would also send
# ~/.netrc credentials to every site that is checked.
def getAsyncProxy(url, config):
    if config.proxy:
        return config.proxy
    parts = urlsplit(url)
    proxy = getproxies().get(parts.scheme)
    # Only check NO_PROXY when there is a proxy: it is the slower lookup
    if not proxy or not parts.hostname or proxy_bypass(parts.hostname):
        return None
    return proxy


# Perform an Async Request and return response details
async def do_async_request(
    method, url, session, config, data=None, customHeaders=None, allowRedirects=True
):
    headers = {"User-Agent": config.userAgent}
    if customHeaders:
        headers.update(customHeaders)
    proxy = getAsyncProxy(url, config)
    try:
        response = await session.request(
            method,
            url,
            proxy=proxy,
            timeout=config.timeout,
            allow_redirects=allowRedirects,
            ssl=False,
            data=data,
            headers=headers,
            max_redirects=10,
        )

        json = None
        try:
            content = await response.text()
        except:
            binaryContent = await response.read()
            encode = chardet.detect(binaryContent)["encoding"]
            content = binaryContent.decode(encode)

        if "Content-Type" in response.headers:
            if "application/json" in response.headers["Content-Type"]:
                # The parsed JSON is only used for metadata: a body that is not
                # strict JSON must not turn the whole response into an error.
                try:
                    json = await response.json()
                except Exception:
                    json = None

        responseData = {
            "url": url,
            "status_code": response.status,
            "headers": response.headers,
            "content": content,
            "json": json,
        }

        if config.verbose:
            config.console.print(
                f"  🆗 Async HTTP Request completed [{method} - {response.status}] {url}"
            )
        return responseData
    except Exception as e:
        if config.verbose:
            config.console.print(f"  ❌ Error in Async HTTP Request [{method}] {url}")
        logError(e, f"Error in Async HTTP Request [{method}] {url}", config)
        return None

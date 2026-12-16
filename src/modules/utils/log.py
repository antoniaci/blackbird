import logging
import traceback

from rich.markup import escape

def logError(e, message, config):
    if str(e) != "":
        error = str(e)
    else:
        error = repr(e)
    stacktrace = traceback.format_exc()
    
    logging.error(f"{message} | {error}")
    logging.error(stacktrace)
    # Some callers (the AI key manager) have no config to pass
    if config is not None and getattr(config, "verbose", False):
        # Messages and errors can quote site responses and user input, which
        # must be printed as text, not parsed as Rich markup
        config.console.print(f"⛔  {escape(message)}")
        config.console.print("     | An error occurred:")
        config.console.print(f"     | {escape(error)}")

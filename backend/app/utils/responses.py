from typing import Any, Optional


def success_response(data: Any = None, message: str = "Success") -> dict:
    """Standard consistent API envelope consumed by React frontend."""
    resp = {"success": True, "message": message}
    if data is not None:
        resp["data"] = data
    return resp

def user_safe_error_message(raw_error: str | None, phase: str | None = None) -> str:
    error = (raw_error or "").lower()
    if any(term in error for term in ("resource_exhausted", "quota", "429", "rate limit")):
        return (
            "Our AI provider is at capacity right now. Your analysis credit has been "
            "refunded — please try again in a few minutes."
        )
    if phase == "timeout" or "timeout" in error or "timed out" in error:
        return (
            "The analysis took too long and was stopped. Your analysis credit has "
            "been refunded — please try again."
        )
    if phase == "interrupted":
        return (
            "This analysis was interrupted by a server restart. Your analysis credit "
            "has been refunded — please run it again."
        )
    return (
        "Something went wrong while analysing this company. Your analysis credit has "
        "been refunded — please try again."
    )


def public_error_log(error_log: dict | None) -> dict | None:
    if not error_log:
        return None
    phase = error_log.get("phase")
    return {
        "message": error_log.get("message") or user_safe_error_message(error_log.get("error"), phase),
        "phase": phase,
    }

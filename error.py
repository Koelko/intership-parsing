class RetryableError(Exception):
    def __init__(self, response):
        super().__init__(f"HTTP {response.status_code}")
        self.response = response

def retry_wait(retry_state):
    wait = 10.0
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    if isinstance(exc, RetryableError) and exc.response is not None:
        retry_after = exc.response.headers.get("Retry-After")
        try:
            wait = float(retry_after) if retry_after else wait
        except ValueError:
            pass
    return wait
import httpx

HttpClient = httpx.AsyncClient


def create_http_client() -> HttpClient:
    return httpx.AsyncClient()

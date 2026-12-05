import sys

import uvicorn

from oa.config import Settings


def main() -> None:
    settings = Settings()
    if problem := settings.missing_credentials():
        sys.exit(f"Erro: {problem}")
    uvicorn.run("oa.main:create_app", factory=True, host="0.0.0.0", port=settings.port)


if __name__ == "__main__":
    main()

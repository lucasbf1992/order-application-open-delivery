import sys

import uvicorn

from oa import db
from oa.config import Settings


def main() -> None:
    settings = Settings()
    try:
        db.check_schema(settings.db_path)
    except db.OutdatedDatabase as error:
        sys.exit(f"Erro: {error}")
    # proxy_headers=False: a origem é a da conexão, não a informada em X-Forwarded-For.
    uvicorn.run(
        "oa.main:create_app", factory=True, host="0.0.0.0", port=settings.port, proxy_headers=False
    )


if __name__ == "__main__":
    main()

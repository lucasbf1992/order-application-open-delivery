import uvicorn

from oa.config import Settings


def main() -> None:
    uvicorn.run("oa.main:create_app", factory=True, host="0.0.0.0", port=Settings().port)


if __name__ == "__main__":
    main()

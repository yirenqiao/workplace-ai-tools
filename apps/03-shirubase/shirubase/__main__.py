"""python -m shirubase [--port 8767] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("ShiruBase", "shirubase", 8767, create)


if __name__ == "__main__":
    main()

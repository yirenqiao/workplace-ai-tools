"""python -m kamizero [--port 8770] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("KamiZero", "kamizero", 8770, create)


if __name__ == "__main__":
    main()

"""python -m hoshicheck [--port 8771] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("HoshiCheck", "hoshicheck", 8771, create)


if __name__ == "__main__":
    main()

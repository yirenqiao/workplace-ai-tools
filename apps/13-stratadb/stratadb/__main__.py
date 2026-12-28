"""python -m stratadb [--port 8777] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("StrataDB", "stratadb", 8777, create)


if __name__ == "__main__":
    main()

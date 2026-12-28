"""python -m datastory [--port 8778] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("DataStory", "datastory", 8778, create)


if __name__ == "__main__":
    main()

"""python -m localmind [--port 8765] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("LocalMind", "localmind", 8765, create)


if __name__ == "__main__":
    main()

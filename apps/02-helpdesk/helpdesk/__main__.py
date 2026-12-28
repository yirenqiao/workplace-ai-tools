"""python -m helpdesk [--port 8766] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("HelpDesk AI", "helpdesk", 8766, create)


if __name__ == "__main__":
    main()

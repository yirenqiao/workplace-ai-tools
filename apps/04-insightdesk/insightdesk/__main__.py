"""python -m insightdesk [--port 8768] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("InsightDesk AI", "insightdesk", 8768, create)


if __name__ == "__main__":
    main()

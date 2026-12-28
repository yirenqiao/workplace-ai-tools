"""python -m chartlantern [--port 8778] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("ChartLantern", "chartlantern", 8778, create)


if __name__ == "__main__":
    main()

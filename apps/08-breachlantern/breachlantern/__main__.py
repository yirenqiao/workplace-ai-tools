"""python -m breachlantern [--port 8772] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("BreachLantern", "breachlantern", 8772, create)


if __name__ == "__main__":
    main()

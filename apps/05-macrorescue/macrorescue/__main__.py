"""python -m macrorescue [--port 8769] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("MacroRescue", "macrorescue", 8769, create)


if __name__ == "__main__":
    main()

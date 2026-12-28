"""python -m vulndojo [--port 8773] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("VulnDojo", "vulndojo", 8773, create)


if __name__ == "__main__":
    main()

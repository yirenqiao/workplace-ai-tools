"""python -m flowforge [--port 8774] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("FlowForge AI", "flowforge", 8774, create)


if __name__ == "__main__":
    main()

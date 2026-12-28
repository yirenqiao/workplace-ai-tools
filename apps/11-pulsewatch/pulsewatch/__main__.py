"""python -m pulsewatch [--port 8775] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("PulseWatch AI", "pulsewatch", 8775, create)


if __name__ == "__main__":
    main()

"""python -m invoicelantern [--port 8770] [--no-browser]"""
from ai_core import webapp

from . import APP, NAME


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main(NAME, APP, 8770, create)


if __name__ == "__main__":
    main()

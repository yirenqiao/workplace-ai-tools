"""python -m agentgate [--port 8776] [--no-browser]"""
from ai_core import webapp


def main() -> None:
    def create():
        from .app import create_app
        return create_app()
    webapp.main("AgentGate", "agentgate", 8776, create)


if __name__ == "__main__":
    main()

"""Entry point: ``python -m rootoftheworld`` launches the game."""

from __future__ import annotations


def main() -> None:
    """Launch the Textual application."""
    from rootoftheworld.ui.app import run_game

    run_game()


if __name__ == "__main__":
    main()

"""Root of the World — a terminal game that gamifies Unix command-line fluency.

The package is layered so the entire game core is testable without the TUI:

    vfs  <-  shell / commands / completion  <-  challenges  <-  combat  <-  worlds
                                                                              ^
                                                          ui (Textual) integrates all

See ``ARCHITECTURE.md`` for the frozen interface contracts.
"""

__version__ = "0.1.0"

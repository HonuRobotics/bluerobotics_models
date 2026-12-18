# AGENTS.md

Operational guide for AI agents working in this repository.

## Documentation

- Follow the project's documentation design in gz-maritime: `docs/reference/design/documentation/design.md` in <https://github.com/HonuRobotics/gz-maritime>. It covers the four page types and the conventions.
- Setup, tutorials and anything that applies to every vehicle live in gz-maritime's docs. This repository's docs hold what is specific to its own code.
- Write US English (center, behavior, modeling), in docs, comments and commit messages.
- When a docs page moves or is renamed, update every link to it, in this repository and in the other two (gz-maritime, bluerobotics_models, holybro_models), so the three sites stay consistent with each other. A `redirects` entry in `docs/conf.py` for the old path is optional while the project is in active development; it becomes required once the docs are released.

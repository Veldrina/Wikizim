"""Install the wiki command, and link its skill for Claude Code and Codex."""

import os
import sys
from pathlib import Path

import install_command

SKILL = install_command.ROOT / "skills" / "wikipedia"
LINKS = [Path.home() / agent / "skills" / SKILL.name for agent in (".claude", ".agents")]


def is_linked(link: Path) -> bool:
    # Compare the directories themselves, because several paths can lead to
    # this project.
    return link.exists() and link.samefile(SKILL)


def make_link(link: Path) -> None:
    if sys.platform == "win32":
        # Unlike a symlink, a junction needs neither administrator rights nor
        # Developer Mode.
        import _winapi

        _winapi.CreateJunction(str(SKILL), str(link))
    else:
        link.symlink_to(SKILL, target_is_directory=True)


def main() -> int:
    for link in LINKS:
        # lexists also finds a broken link.
        if os.path.lexists(link) and not is_linked(link):
            print(
                f"install-tool: {link} already exists and does not lead to {SKILL}."
                " Remove it, then try again.",
                file=sys.stderr,
            )
            return 1
    if status := install_command.main():
        return status
    for link in LINKS:
        if not is_linked(link):
            link.parent.mkdir(parents=True, exist_ok=True)
            make_link(link)
            if not is_linked(link):
                # Windows creates a junction to a network drive without an
                # error, but cannot follow it.
                link.rmdir()
                print(
                    f"install-tool: a link to {SKILL} does not work."
                    " Move this repository to a local drive, then try again.",
                    file=sys.stderr,
                )
                return 1
        print(f"install-tool: linked {link}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

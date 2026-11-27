
import sys
import subprocess
from pathlib import Path


def get_tools_directory() -> Path:
    """Locate the tools directory in script or executable mode."""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path(__file__).resolve().parent


def run_organizer(tools_directory: Path) -> bool:
    """Run the organizer and report whether sorting succeeded."""

    organizer = tools_directory / "ESO_Organizer.exe"

    if not organizer.is_file():
        print(f"ERROR: Organizer not found: {organizer}")
        return False

    print("Organizing custom empires...")
    print()

    try:
        result = subprocess.run(
            [str(organizer), "--apply"],
            cwd=str(tools_directory),
            check=False
        )

        return result.returncode == 0

    except OSError as error:
        print(f"ERROR: Unable to execute organizer: {error}")
        return False


def confirm_launch_after_failure() -> bool:
    """Allow the user to continue without sorting."""

    print()
    print("Empire organization was unsuccessful.")
    print("You may continue launching Stellaris without sorting.")
    print()

    try:
        response = input(
            "Continue launching Stellaris? [y/N]: "
        ).strip().lower()

        return response in ("y", "yes")

    except (EOFError, KeyboardInterrupt):
        return False


def launch_game(command: list[str]) -> int:
    """Execute the original Steam launch command."""

    print()
    print("Launching Stellaris...")

    try:
        return subprocess.call(command)

    except OSError as error:
        print(f"ERROR: Unable to launch Stellaris: {error}")
        input("Press Enter to exit...")
        return 1


def main() -> int:
    """Organize custom empires before launching Stellaris."""

    print("=" * 50)
    print("Empire Selection Organizer")
    print("=" * 50)
    print()

    command = sys.argv[1:]

    if not command:
        print("ERROR: No Steam launch command was provided.")
        input("Press Enter to exit...")
        return 1

    tools_directory = get_tools_directory()

    # Complete sorting before starting the original launcher.
    success = run_organizer(tools_directory)

    if not success:
        if not confirm_launch_after_failure():
            print("Launch cancelled.")
            return 1

    else:
        print()
        print("Empire organization completed successfully.")

    # Preserve the original Steam executable and arguments.
    return launch_game(command)


if __name__ == "__main__":
    sys.exit(main())

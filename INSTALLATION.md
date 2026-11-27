# Installation

1. Subscribe to Empire Selection Organizer on Steam Workshop (once published), and enable it in your Stellaris playset. Do not enable duplicate local and Workshop copies.
2. Download the matching Windows automation ZIP from the project's GitHub Releases page (once published). Extract the entire archive to a folder of your choice. Keep its tools and eso_resources folders alongside ESO_Setup.exe.
3. Close Stellaris and its launcher. If you have never created a custom empire, create and save one, then exit the game so the empire design file exists.
4. Run ESO_Setup.exe. Confirm that the package is ready and the empire file is detected. Click Install ESO and confirm. Installation is per-user under %LOCALAPPDATA%\EmpireSelectionOrganizer.
5. Click Copy launch option. In Steam, open Stellaris Properties > General > Launch Options. Save any existing options first. Use the copied wrapper command containing %command%; preserve compatible existing arguments after %command%. If another wrapper is already configured, use manual sorting until you can resolve the conflict.
6. Launch Stellaris through Steam with the mod enabled. The organizer runs before the original launch command. Open empire selection and verify the authority groups.

Python and administrator privileges are not normally required. Keep the extracted setup package for maintenance. The installer does not change Steam settings or install the Stellaris mod for you. Keep security protections enabled. Verify downloads before authorizing any executable.

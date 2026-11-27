# User guide

- Analyze collection: read-only preview of category counts.
- Organize now: group the current collection and create a backup if changes are needed. Close Stellaris first.
- Remove separators: delete ESO separator entries, preserving ordinary empire definitions in their current order. Automatic sorting recreates them at the next Steam launch.
- Restore backup: select an ESO backup belonging to the active empire file in its own directory. Restoration replaces the entire collection, so newer designs may be absent. ESO backs up the current file before a changed restoration.
- Open backup directory: opens the directory containing the empire file and timestamped .eso-*.bak backups. Keep important backups separately.
- Update / repair: close Stellaris and its launcher, run setup from the extracted matching release package and select Update / repair. The previous installed utility is retained in a recovery directory. Repair can restore missing payload files in a recognized installation.
- Uninstall ESO: remove the ESO wrapper from Steam launch options while preserving unrelated options, close the game and launcher, then use Uninstall ESO in setup. This removes separators and the installed utility while retaining empire backups. Disable or unsubscribe from the mod separately. If uninstall fails, follow the reported error before removing files manually.

The organizer preserves ordinary empire blocks byte-for-byte during sorting, but normalizes spacing between blocks. It does not restore original cross-category creation order when separators are removed. The game may rewrite the file itself during normal use. If the mod is disabled while separators remain, they can appear as invalid or generic empire entries. Remove separators before disabling the mod.

# Local settings. Edit this file to match your environment.

from aqt.profiles import ProfileManager

PACKAGE = "ankiwebview_inspector"

# The standard installation (honoring $ANKI_BASE, like Anki itself on
# startup), plus any additional installations you want to link into:
# Anki loads add-ons from "<base>/addons21".
ADDONS21_DIRS = [
    ProfileManager.get_created_base_folder(None) / "addons21",
    # Add another installation here, e.g.:
    # "~/path/to/another/base/addons21",
]

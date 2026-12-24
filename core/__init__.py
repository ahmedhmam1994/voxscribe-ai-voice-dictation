"""VoxScribe's non-UI code."""

import os

# Set before huggingface_hub is first imported. During a first download it checks
# whether Windows allows symlinks while its other threads already assume yes, so
# now and then a file fails with "[WinError 1314] A required privilege is not
# held by the client" and the model does not load. Without symlinks the files are
# simply moved into place; models already downloaded keep working.
if os.name == "nt":
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")

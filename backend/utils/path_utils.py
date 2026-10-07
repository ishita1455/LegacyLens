"""
Path utilities for translating Windows paths to Docker container paths.

Any Windows path  X:\some\folder  is translated to  /mnt/x/some/folder
which matches the volume mounts in docker-compose.yml:
  C:\  ->  /mnt/c
  D:\  ->  /mnt/d
  (etc.)

Unix paths that already start with /mnt/ or /projects/ are passed through.
"""

import re


def translate_to_container_path(path: str) -> str:
    """Translate any absolute path to its Docker container equivalent.

    Examples
    --------
    C:\\projects\\SketchFill       -> /mnt/c/projects/SketchFill
    C:/Users/daksh/repos/myapp    -> /mnt/c/Users/daksh/repos/myapp
    D:\\work\\legacy               -> /mnt/d/work/legacy
    /mnt/c/projects/repo          -> /mnt/c/projects/repo  (unchanged)
    /projects/repo                -> /projects/repo        (legacy, unchanged)
    """
    if not path:
        return path

    # Already a container-style Unix path — pass through
    if path.startswith('/'):
        return path.replace('\\', '/')

    # Windows path: X:\... or X:/...
    windows_pattern = re.compile(r'^([A-Za-z]):[/\\](.*)', re.DOTALL)
    match = windows_pattern.match(path)
    if match:
        drive_letter = match.group(1).lower()
        rest = match.group(2).replace('\\', '/')
        # Strip trailing slash from rest if empty
        if rest:
            return f'/mnt/{drive_letter}/{rest}'
        return f'/mnt/{drive_letter}'

    # Relative or unrecognised — return with forward slashes
    return path.replace('\\', '/')


def is_outside_container_mount(path: str) -> bool:
    """Return True if the path cannot be reached inside the Docker container.

    Valid paths are:
    - Already a Unix path starting with /
    - Any Windows absolute path  X:\...  (all drives are mounted under /mnt/<x>)

    Returns False (i.e. path IS reachable) for any absolute path.
    Returns True only for clearly relative or malformed paths.
    """
    if not path:
        return True

    # Unix paths are fine
    if path.startswith('/'):
        return False

    # Any Windows absolute path (any drive letter)
    if re.match(r'^[A-Za-z]:[/\\]', path):
        return False

    # Relative paths or other formats are not reachable
    return True
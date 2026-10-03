"""
Path utilities for translating Windows paths to Docker container paths.

Handles automatic conversion of Windows paths like C:\projects\X to /projects/X
where C:\projects is mounted as /projects in the Docker container.
"""

import re


def translate_to_container_path(path: str) -> str:
    """
    Translate a Windows path to a Docker container path.
    
    Examples:
        C:\projects\SketchFill -> /projects/SketchFill
        C:\\projects\\repo -> /projects/repo
        /projects/repo -> /projects/repo (no change)
    
    Args:
        path: The path to translate (can be Windows or Unix style)
    
    Returns:
        Container path suitable for Docker volume mount
    """
    # If already a Unix path starting with /projects, return as-is
    if path.startswith('/projects/'):
        return path
    
    # Windows path pattern: C:\projects\ or C:/projects/
    # Case-insensitive match
    windows_pattern = re.compile(r'^[A-Za-z]:[/\\]projects[/\\]', re.IGNORECASE)
    
    if windows_pattern.match(path):
        # Extract everything after 'projects\'
        # Replace backslashes with forward slashes
        normalized = path.replace('\\', '/')
        # Extract the part after 'projects/'
        parts = re.split(r'[/\\]projects[/\\]', normalized, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 2:
            return f'/projects/{parts[1]}'
    
    # If no conversion needed, return as-is
    return path.replace('\\', '/')


def is_outside_container_mount(path: str) -> bool:
    """
    Determine whether a path is reachable inside the Docker container.

    The container only mounts paths under C:\\projects\\ (or any drive letter
    followed by \\projects\\) as /projects/.  Any other path cannot be reached
    from inside the container.

    Args:
        path: The path to check (Windows or Unix style)

    Returns:
        False if the path is under /projects/ or C:\\projects\\ (valid mount)
        True  if the path is outside any known mount point
    """
    # Already a valid container path
    if path.startswith('/projects/'):
        return False

    # Any Windows drive letter followed by projects\ or projects/
    windows_projects_pattern = re.compile(
        r'^[A-Za-z]:[/\\]projects[/\\]', re.IGNORECASE
    )
    if windows_projects_pattern.match(path):
        return False

    # Everything else is outside the container mount
    return True

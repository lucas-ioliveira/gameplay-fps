import os


def _safe_username(instance) -> str:
    user = getattr(instance, 'user', None)
    if user and getattr(user, 'username', None):
        return ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in user.username.lower())
    return 'shared'


def clip_video_upload_path(instance, filename: str) -> str:
    _, ext = os.path.splitext(filename)
    code = getattr(instance, 'external_id', None) or 'clip'
    return f"users/{_safe_username(instance)}/clips/{code}{ext.lower() or '.mp4'}"


def clip_vertical_upload_path(instance, filename: str) -> str:
    _, ext = os.path.splitext(filename)
    code = getattr(instance, 'external_id', None) or 'vertical'
    return f"users/{_safe_username(instance)}/highlights_9x16/{code}{ext.lower() or '.mp4'}"


def clip_storyboard_upload_path(instance, filename: str) -> str:
    _, ext = os.path.splitext(filename)
    code = getattr(instance, 'external_id', None) or 'sb'
    return f"users/{_safe_username(instance)}/storyboards/{code}{ext.lower() or '.jpg'}"


def setup_screenshot_upload_path(instance, filename: str) -> str:
    _, ext = os.path.splitext(filename)
    setup = getattr(instance, 'setup', None)
    user = getattr(setup, 'user', None)
    uname = (
        ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in user.username.lower())
        if user and getattr(user, 'username', None)
        else 'shared'
    )
    setup_id = getattr(setup, 'id', 'new')
    safe_base = ''.join(c if c.isalnum() or c in ('-', '_') else '_' for c in os.path.splitext(filename)[0])[:40]
    return f"users/{uname}/setups/{setup_id}/{safe_base or 'print'}{ext.lower() or '.jpg'}"

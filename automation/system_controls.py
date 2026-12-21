"""Speaker volume and screen brightness, set through Windows APIs and read back to verify."""
import os


class ControlError(RuntimeError):
    pass


def _endpoint():
    if os.name != "nt":
        raise ControlError("Volume control needs Windows.")
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except ImportError as exc:
        raise ControlError("The 'pycaw' package is missing. Run setup.bat again.") from exc
    comtypes.CoInitialize()          # tools run on worker threads
    speakers = AudioUtilities.GetSpeakers()
    if hasattr(speakers, "EndpointVolume"):
        return speakers.EndpointVolume
    raw = speakers.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return raw.QueryInterface(IAudioEndpointVolume)


def get_volume() -> int:
    return round(_endpoint().GetMasterVolumeLevelScalar() * 100)


def set_volume(level: int) -> int:
    level = max(0, min(100, int(level)))
    end = _endpoint()
    end.SetMasterVolumeLevelScalar(level / 100, None)
    if level > 0:
        end.SetMute(0, None)
    return get_volume()


def set_mute(on: bool) -> None:
    _endpoint().SetMute(int(on), None)


def _sbc():
    try:
        import screen_brightness_control as sbc
        return sbc
    except ImportError as exc:
        raise ControlError("The 'screen-brightness-control' package is missing. Run setup.bat again.") from exc


def get_brightness() -> int:
    try:
        return int(_sbc().get_brightness()[0])
    except ControlError:
        raise
    except Exception as exc:
        raise ControlError("This screen does not allow Windows to read its brightness.") from exc


def set_brightness(level: int) -> int:
    level = max(0, min(100, int(level)))
    try:
        _sbc().set_brightness(level)
    except ControlError:
        raise
    except Exception as exc:
        raise ControlError("This screen does not allow Windows to change its brightness "
                           "(for external monitors, enable DDC/CI in the monitor menu).") from exc
    return get_brightness()

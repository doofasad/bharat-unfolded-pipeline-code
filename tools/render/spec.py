"""One place for the render size.

1 = 1080x1920 (the default, and what posts today) and 2 = 2160x3840 (4K, opt in with "scale": 2).
History: the default was 1, then briefly 2 on 11 Dec 2026, then back to 1 the same evening when the
owner took 4K off the critical path until a 4K file can survive the upload. The crf cap stays, so a 4K
episode renders at a sane size whenever it is switched back on. Every geometry constant in the renderer is written for 1080x1920 and multiplied by
the scale, so one number switches the whole look.
"""
BASE_W, BASE_H, FPS = 1080, 1920, 30


# 1080p is the default again: the owner said on 11 Dec 2026 to take 4K off the critical path until a
# file that size survives the upload. 4K is still one key away ("scale": 2 in meta.json) and the crf
# cap below is kept, so the work resumes without another change.
DEFAULT_SCALE = 1


def scale_of(meta):
    try:
        k = int((meta or {}).get("scale", DEFAULT_SCALE))
    except (TypeError, ValueError):
        k = DEFAULT_SCALE
    return k if k in (1, 2, 3) else DEFAULT_SCALE


def size(meta):
    k = scale_of(meta)
    return BASE_W * k, BASE_H * k


def px(v, k):
    return int(round(v * k))


# 4K bitrate is capped by crf, and crf 18 at 4K produced 9 MB per second, which is a 360 MB episode.
# crf 26 at the same preset lands a 40 second episode in the 60 to 100 MB window; meta.json may carry
# "crf" to override it for one episode.
CRF_4K = 26
CRF_1080 = 14


def x264(k, crf=None):
    """Encoder settings by size. Measured: 1080x1920 veryfast crf14 runs at 7.5 fps, 2160x3840
    ultrafast at 7.2 fps. Preset stays ultrafast at 4K to keep the wall clock near the 1080p run; crf
    is what holds the file size down."""
    if crf is None:
        crf = CRF_4K if k > 1 else CRF_1080
    return ("ultrafast", int(crf)) if k > 1 else ("veryfast", int(crf))

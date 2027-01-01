"""Portable Form3D JSON and compressed NumPy array records."""
from base64 import b64encode
from io import BytesIO
import json


def b64(data):
    return b64encode(data).decode("ascii")


def encode(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False)


def store(**arrays):
    import numpy as np

    stream = BytesIO()
    np.savez_compressed(stream, **arrays)
    return stream.getvalue()


def unpack(blob):
    import numpy as np

    with np.load(BytesIO(blob), allow_pickle=False) as source:
        return dict(source)

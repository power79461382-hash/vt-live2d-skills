"""Read back our *newly generated* rig via the user's installed Cubism Core.

Never load a library from a picture, a model directory, or a downloaded archive.
No redistributable SDK or VTube Studio files are included in this tool.
"""

import ctypes as c
from ctypes import POINTER as Ptr
import os
from pathlib import Path
import re
import sys

import numpy as np

from .moc import require

Int32 = c.c_int32
U = c.c_uint32
F = c.c_float
P = c.c_void_p


def locate_core(explicit=None):
    explicit = explicit or os.environ.get("VT_CUBISM_CORE")
    if explicit:
        path = Path(explicit).expanduser()
        require(
            path.is_absolute() and path.is_file(), "Pass the absolute path to your trusted Cubism Core."
        )
        return path.resolve()
    paths = []
    if sys.platform == "win32":
        import winreg

        for key in (r"Software\Valve\Steam",):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    paths.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
            except OSError:
                pass
        paths.extend(
            Path(x)
            for x in [
                r"C:\Program Files (x86)\Steam",
                r"D:\Program Files (x86)\Steam",
                r"D:\SteamLibrary",
                r"D:\Steam",
            ]
        )
        for path in paths[:]:
            vdf = path / "steamapps/libraryfolders.vdf"
            if vdf.is_file():
                entries = re.findall(r'"path"\s+"([A-Za-z]:\\[^"]+)"', vdf.read_text(encoding="utf-8-sig"))
                paths.extend(Path(x.replace("\\\\", "\\")) for x in entries)
        for p in paths:
            dll = p / "steamapps/common/VTube Studio/VTube Studio_Data/Plugins/x86_64/Live2DCubismCore.dll"
            if dll.is_absolute() and dll.is_file():
                return dll.resolve()
    raise FileNotFoundError(
        "No installed Core found. Set VT_CUBISM_CORE or use --core with your trusted "
        "Live2DCubismCore.dll / .dylib / .so. Do not download random DLLs."
    )


def aligned(n):
    backing = c.create_string_buffer(n + 64)
    return backing, (c.addressof(backing) + 63) & -64


class Core:
    def __init__(self, library, data):
        require(1984 < len(data) < 128 * 1024**2 and data[:5] == b"MOC3\x03", "Not a OnePic MOC")
        lib = self.lib = c.CDLL(str(library))

        def api(name, result, *types):
            fun = getattr(lib, "csm" + name)
            fun.restype, fun.argtypes = result, list(types)
            return fun

        self.version = api("GetVersion", U)()
        self._mem1, ptr = aligned(len(data))
        c.memmove(ptr, data, len(data))
        consistent = api("HasMocConsistency", Int32, P, U)(ptr, len(data))
        require(consistent == 1, "Cubism Core rejected the MOC3 structure.")
        moc = api("ReviveMocInPlace", P, P, U)(ptr, len(data))
        require(moc, "ReviveMocInPlace failed")
        size = api("GetSizeofModel", U, P)(moc)
        require(0 < size < 256 * 1024**2, "Invalid Core model size")
        self._mem2, ptr = aligned(size)
        model = self.model = api("InitializeModelInPlace", P, P, P, U)(moc, ptr, size)
        require(model, "InitializeModelInPlace failed")
        canvas, org, scale = (F * 2)(), (F * 2)(), F()
        api("ReadCanvasInfo", None, P, Ptr(F), Ptr(F), Ptr(F))(model, canvas, org, c.byref(scale))
        self.size = tuple(round(x) for x in canvas)
        self.origin, self.ppu = np.array(org), scale.value

        def column(name, typ):
            return api("Get" + name, Ptr(typ), P)(model)

        def names(key):
            n = api("Get" + key + "Count", Int32, P)(model)
            require(0 < n < 2048, "Invalid Core count")
            ids = column(key + "Ids", c.c_char_p)
            return [ids[j].decode("ascii") for j in range(n)]

        self.names, self.params = names("Drawable"), names("Parameter")
        n, count = len(self.names), len(self.params)

        def fixed(key, dtype=Int32):
            return np.ctypeslib.as_array(column("Drawable" + key, dtype), (n,)).copy()

        def mat(key, counts, dtype, stride):
            ptrs = column("Drawable" + key, Ptr(dtype))
            return [
                np.ctypeslib.as_array(ptrs[j], (int(k) * stride,)) if k else np.empty(0, int)
                for j, k in enumerate(counts)
            ]

        self.page = fixed("TextureIndices")
        vertices = fixed("VertexCounts")
        self._pos = mat("VertexPositions", vertices, F, 2)
        self.uv = [a.reshape(-1, 2).copy() for a in mat("VertexUvs", vertices, F, 2)]
        self.tris = [
            a.astype(np.int32).reshape(-1, 3) for a in mat("Indices", fixed("IndexCounts"), c.c_uint16, 1)
        ]
        self.masks = [a.copy() for a in mat("Masks", fixed("MaskCounts"), Int32, 1)]
        self._alpha = np.ctypeslib.as_array(column("DrawableOpacities", F), (n,))
        self._order = np.ctypeslib.as_array(column("DrawableRenderOrders", Int32), (n,))
        self.values, self.low, self.high, self.default = [
            np.ctypeslib.as_array(column("Parameter" + key, F), (count,))
            for key in ("Values", "MinimumValues", "MaximumValues", "DefaultValues")
        ]
        self.index = {k: i for i, k in enumerate(self.params)}
        self.update = api("UpdateModel", None, P)
        self.reset = api("ResetDrawableDynamicFlags", None, P)

    def pose(self, settings):
        self.values[:] = self.default
        for k, v in settings.items():
            i = self.index[k]
            self.values[i] = min(self.high[i], max(self.low[i], v))
        self.reset(self.model)
        self.update(self.model)
        xy = [a.reshape(-1, 2) * (self.ppu, -self.ppu) + self.origin for a in self._pos]
        return xy, self._alpha.copy(), self._order.copy()

# Upscales PNGs 4x with a Real-ESRGAN model on the CPU (numpy only, no PyTorch); the .pth weights are read without running any of their pickled code. "lanczos" in place of a model gives a plain resize, for testing the pipeline.
#   python -P -E hd_upscale.py <model.pth | lanczos> <in png or dir> <out dir> [--tile 128] [--pad 16] [--jobs 6]
#                              [--device cuda [--half] [--sizes-vary]] [--skip-done]   (cuda: PyTorch, the WSL venv
#                              ~/venvs/dw12-upscale; --sizes-vary: many picture sizes, no per-size tuning)
#   python -P -E hd_upscale.py grain <source dir> <upscaled dir> <out dir> [--amount 0.7] [--restore 1.5]   (below)
# Architectures as Real-ESRGAN defines them (BSD-3, github.com/xinntao/Real-ESRGAN): RRDBNet (RealESRGAN_x4plus,
# _anime_6B) and SRVGGNetCompact (realesr-general-x4v3, realesr-animevideov3). Run with python -P -E: nothing is
# imported from the current or the script's directory (-I would also drop the user site, where numpy is).
import multiprocessing
import pickle
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

# ---- weights: a torch zip checkpoint, unpickled with only the names a plain state dict uses ----

DTYPES = {"FloatStorage": np.float32, "HalfStorage": np.float16, "DoubleStorage": np.float64}


class _Storage:
    def __init__(self, data):
        self.data = data


class _Dict(dict):
    """collections.OrderedDict stand-in (torch sets _metadata on it)."""


def _rebuild_tensor(storage, offset, size, stride, *_):
    a = storage.data
    if not size:
        return a[offset:offset + 1].reshape(()).astype(np.float32)
    v = np.lib.stride_tricks.as_strided(a[offset:], shape=tuple(size), strides=[s * a.itemsize for s in stride])
    return v.astype(np.float32)


def _rebuild_parameter(data, *_):
    return data


ALLOWED = {("collections", "OrderedDict"): _Dict, ("torch._utils", "_rebuild_tensor_v2"): _rebuild_tensor,
           ("torch._utils", "_rebuild_parameter"): _rebuild_parameter}


class _Unpickler(pickle.Unpickler):
    def __init__(self, f, zf, prefix):
        super().__init__(f)
        self.zf, self.prefix = zf, prefix

    def find_class(self, module, name):
        if (module, name) in ALLOWED:
            return ALLOWED[(module, name)]
        if module == "torch" and name in DTYPES:
            return name   # a storage type: only named in persistent ids
        raise pickle.UnpicklingError(f"not a plain weights file (it names {module}.{name})")

    def persistent_load(self, pid):
        if not (isinstance(pid, tuple) and len(pid) == 5 and pid[0] == "storage" and pid[1] in DTYPES):
            raise pickle.UnpicklingError(f"unexpected storage reference {pid!r:.80}")
        _, stype, key, _, numel = pid
        raw = self.zf.read(f"{self.prefix}/data/{key}")
        return _Storage(np.frombuffer(raw, dtype=DTYPES[stype])[:numel])


def load_weights(path):
    with zipfile.ZipFile(path) as zf:
        pkl = [n for n in zf.namelist() if n.endswith("/data.pkl")]
        if len(pkl) != 1:
            sys.exit(f"{path}: not a torch zip checkpoint")
        prefix = pkl[0][:-len("/data.pkl")]
        with zf.open(pkl[0]) as f:
            obj = _Unpickler(f, zf, prefix).load()
    for key in ("params_ema", "params"):   # Real-ESRGAN keeps the EMA weights when there are both
        if isinstance(obj, dict) and key in obj:
            obj = obj[key]
            break
    return {k: np.ascontiguousarray(v, dtype=np.float32) for k, v in obj.items()}


# ---- layers on (C, H, W) float32 ----

def conv(x, w, b, budget=128 << 20):
    """3 x 3 convolution, zero padding 1; columns built in row strips of at most `budget` bytes."""
    cout, cin = w.shape[:2]
    h, wd = x.shape[1:]
    xp = np.pad(x, ((0, 0), (1, 1), (1, 1)))
    wm = w.reshape(cout, cin * 9)
    out = np.empty((cout, h, wd), np.float32)
    rows = max(1, budget // (cin * 9 * wd * 4))
    for r0 in range(0, h, rows):
        r1 = min(h, r0 + rows)
        cols = np.empty((cin, 9, r1 - r0, wd), np.float32)
        for k in range(9):
            dy, dx = divmod(k, 3)
            cols[:, k] = xp[:, r0 + dy:r1 + dy, dx:dx + wd]
        out[:, r0:r1] = (wm @ cols.reshape(cin * 9, -1)).reshape(cout, r1 - r0, wd)
    out += b[:, None, None]
    return out


def lrelu(x):
    return np.maximum(x, 0.2 * x, out=x)


def up2(x):
    return x.repeat(2, axis=1).repeat(2, axis=2)


def rdb(x, p, pre):
    """ResidualDenseBlock: 5 convs over the growing concatenation; one shared column buffer for all of them."""
    nf, (h, w) = x.shape[0], x.shape[1:]
    gc = p[pre + "conv1.weight"].shape[0]
    cols = np.empty((nf + 4 * gc, 9, h, w), np.float32)

    def fill(c0, t):
        tp = np.pad(t, ((0, 0), (1, 1), (1, 1)))
        for k in range(9):
            dy, dx = divmod(k, 3)
            cols[c0:c0 + t.shape[0], k] = tp[:, dy:dy + h, dx:dx + w]

    fill(0, x)
    c = nf
    for i in range(1, 6):
        wt, b = p[f"{pre}conv{i}.weight"], p[f"{pre}conv{i}.bias"]
        y = (wt.reshape(wt.shape[0], -1) @ cols[:c].reshape(c * 9, -1)).reshape(-1, h, w)
        y += b[:, None, None]
        if i == 5:
            return y * 0.2 + x
        lrelu(y)
        fill(c, y)
        c += y.shape[0]


def rrdbnet(x, p):
    nb = len({k.split(".")[1] for k in p if k.startswith("body.")})
    feat = conv(x, p["conv_first.weight"], p["conv_first.bias"])
    t = feat
    for i in range(nb):
        o = t
        for j in (1, 2, 3):
            o = rdb(o, p, f"body.{i}.rdb{j}.")
        t = o * 0.2 + t
    feat = feat + conv(t, p["conv_body.weight"], p["conv_body.bias"])
    feat = lrelu(conv(up2(feat), p["conv_up1.weight"], p["conv_up1.bias"]))
    feat = lrelu(conv(up2(feat), p["conv_up2.weight"], p["conv_up2.bias"]))
    return conv(lrelu(conv(feat, p["conv_hr.weight"], p["conv_hr.bias"])), p["conv_last.weight"], p["conv_last.bias"])


def srvgg(x, p):
    t, i = x, 0
    while f"body.{i}.weight" in p:
        w = p[f"body.{i}.weight"]
        if w.ndim == 4:
            t = conv(t, w, p[f"body.{i}.bias"])
        else:   # PReLU, one slope per channel
            t = np.maximum(t, 0) + w[:, None, None] * np.minimum(t, 0)
        i += 1
    r = int(round((t.shape[0] // 3) ** 0.5))
    c, h, w = 3, t.shape[1], t.shape[2]
    t = t.reshape(c, r, r, h, w).transpose(0, 3, 1, 4, 2).reshape(c, h * r, w * r)   # pixel shuffle
    return t + x.repeat(r, axis=1).repeat(r, axis=2)


def model_of(p):
    if "conv_first.weight" in p:
        if p["conv_first.weight"].shape[1] != 3:
            sys.exit("only the 4x RRDBNet models (3 input channels) are supported")
        return rrdbnet
    if "body.0.weight" in p:
        return srvgg
    sys.exit("unknown model: neither RRDBNet nor SRVGGNetCompact keys")


# Worker processes: numpy's OpenBLAS here runs a matrix product on at most 2 threads, so patches go to several
# processes side by side. Each loads the weights once.
_net = None


def _start(model):
    global _net
    p = load_weights(model)
    _net = (model_of(p), p)


def _patch(job):
    key, x = job
    return key, _net[0](x, _net[1])


def gpu_runner(p, half=False, benchmark=True):
    """The same networks in PyTorch on the GPU (--device cuda: the WSL venv, work/NATIVE_PORT_PLAN.md §8). The
    weights are the numpy arrays load_weights read; only torch's tensor operations are used. Returns run()."""
    import torch
    import torch.nn.functional as F

    dev = torch.device("cuda")
    dtype = torch.float16 if half else torch.float32
    torch.backends.cudnn.benchmark = benchmark   # tunes per input size: off for pictures of many sizes
    q = {k: torch.from_numpy(v).to(dev, dtype) for k, v in p.items()}

    def conv(x, n):
        return F.conv2d(x, q[n + ".weight"], q[n + ".bias"], padding=1)

    def lrelu(x):
        return F.leaky_relu(x, 0.2)

    def rdb(x, pre):
        xs = [x]
        for i in range(1, 5):
            xs.append(lrelu(conv(torch.cat(xs, 1), f"{pre}conv{i}")))
        return conv(torch.cat(xs, 1), f"{pre}conv5") * 0.2 + x

    def rrdb_net(x):
        nb = len({k.split(".")[1] for k in q if k.startswith("body.")})
        feat = conv(x, "conv_first")
        t = feat
        for i in range(nb):
            o = t
            for j in (1, 2, 3):
                o = rdb(o, f"body.{i}.rdb{j}.")
            t = o * 0.2 + t
        feat = feat + conv(t, "conv_body")
        feat = lrelu(conv(F.interpolate(feat, scale_factor=2, mode="nearest"), "conv_up1"))
        feat = lrelu(conv(F.interpolate(feat, scale_factor=2, mode="nearest"), "conv_up2"))
        return conv(lrelu(conv(feat, "conv_hr")), "conv_last")

    def srvgg_net(x):
        t, i = x, 0
        while f"body.{i}.weight" in q:
            w = q[f"body.{i}.weight"]
            t = F.conv2d(t, w, q[f"body.{i}.bias"], padding=1) if w.dim() == 4 else F.prelu(t, w)
            i += 1
        r = int(round((t.shape[1] // 3) ** 0.5))
        return F.pixel_shuffle(t, r) + F.interpolate(x, scale_factor=r, mode="nearest")

    net = rrdb_net if "conv_first.weight" in q else srvgg_net

    @torch.inference_mode()
    def run(jobs):
        for key, x in jobs:
            y = net(torch.from_numpy(x)[None].to(dev, dtype))
            yield key, y[0].float().cpu().numpy()

    return run


def upscale(img, run, tile, pad, scale=4):
    """img (3, H, W) in 0..1: run in tiles with `pad` texels of context each side, pasted back without seams.
    run maps an iterable of (key, patch) to (key, result) pairs, in any order."""
    _, h, w = img.shape
    out = np.zeros((3, h * scale, w * scale), np.float32)
    jobs, where = [], {}
    for y0 in range(0, h, tile):
        for x0 in range(0, w, tile):
            y1, x1 = min(h, y0 + tile), min(w, x0 + tile)
            py0, px0, py1, px1 = max(0, y0 - pad), max(0, x0 - pad), min(h, y1 + pad), min(w, x1 + pad)
            jobs.append(((y0, x0), np.ascontiguousarray(img[:, py0:py1, px0:px1])))
            where[(y0, x0)] = (y1, x1, py0, px0)
    for (y0, x0), r in run(jobs):
        y1, x1, py0, px0 = where[(y0, x0)]
        out[:, y0 * scale:y1 * scale, x0 * scale:x1 * scale] = \
            r[:, (y0 - py0) * scale:(y1 - py0) * scale, (x0 - px0) * scale:(x1 - px0) * scale]
    return out


def low_difference(src, big, sigma):
    """How much the source's local colour (blurred over sigma source texels) differs from the upscaled picture's, at
    the upscaled size: both blurred at the source's resolution (the picture area-averaged down first), the
    difference scaled up bilinearly."""
    s = big.width // src.width
    lo_src = np.asarray(src.filter(ImageFilter.GaussianBlur(sigma)), np.float32)
    lo_big = np.asarray(big.reduce(s).filter(ImageFilter.GaussianBlur(sigma)), np.float32)
    d = lo_src - lo_big
    out = np.empty((big.height, big.width, 3), np.float32)
    for c in range(3):
        out[..., c] = np.asarray(Image.fromarray(d[..., c], mode="F").resize(big.size, Image.BILINEAR), np.float32)
    return out


def grain(src, big, amount, restore=1.5):
    """The upscaled picture with the source's fine texture put back where the model smoothed it away (the models
    take a background's grain for noise): the high frequencies of a plain Lanczos resize, faded out where the
    model's picture has edges of its own, so those stay as the model drew them. restore: first the source's own
    local colour (blurred over that many source texels) replaces the model's, keeping the model's detail: the
    model darkens dark, textured art (by 3 % on average over the backgrounds, up to 17 %)."""
    s = big.width // src.width
    lz = src.resize(big.size, Image.LANCZOS)
    hf = np.asarray(lz, np.float32) - np.asarray(lz.filter(ImageFilter.GaussianBlur(0.6 * s)), np.float32)
    a = np.asarray(big, np.float32)
    if restore > 0:
        a = a + low_difference(src, big, restore)
    gy, gx = np.gradient(a @ np.array([0.299, 0.587, 0.114], np.float32))
    edges = Image.fromarray(np.clip(np.hypot(gx, gy) * 4, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(s))
    w = amount * np.exp(-(np.asarray(edges, np.float32) / 4 / 6.0) ** 2)
    return Image.fromarray(np.clip(a + w[..., None] * hf + 0.5, 0, 255).astype(np.uint8))


def _grain_file(job):
    src, big, out, amount, restore = job
    grain(Image.open(src).convert("RGB"), Image.open(big).convert("RGB"), amount, restore).save(out)
    return f"{big.name}: texture put back ({amount}), colour restored ({restore})"


def main():
    a = sys.argv[1:]
    if a[:1] == ["grain"] and len(a) >= 4:
        amount = float(a[a.index("--amount") + 1]) if "--amount" in a else 0.7
        restore = float(a[a.index("--restore") + 1]) if "--restore" in a else 1.5
        Path(a[3]).mkdir(parents=True, exist_ok=True)
        todo = [(Path(a[1]) / f.name, f, Path(a[3]) / f.name, amount, restore)
                for f in sorted(Path(a[2]).glob("*.png"))]
        with multiprocessing.Pool(int(a[a.index("--jobs") + 1]) if "--jobs" in a else 8) as pool:
            for msg in pool.imap(_grain_file, todo):
                print(msg)
        return
    if len(a) < 3:
        sys.exit("".join(open(__file__).readlines()[1:3]))
    model, src, out = a[0], Path(a[1]), Path(a[2])
    tile = int(a[a.index("--tile") + 1]) if "--tile" in a else 128
    pad = int(a[a.index("--pad") + 1]) if "--pad" in a else 16
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 6
    device = a[a.index("--device") + 1] if "--device" in a else "cpu"
    out.mkdir(parents=True, exist_ok=True)
    pngs = sorted(src.glob("*.png")) if src.is_dir() else [src]
    if "--skip-done" in a:   # a run that was stopped: leave the pictures already made
        pngs = [f for f in pngs if not (out / f.name).exists()]
    if model != "lanczos":
        p = load_weights(model)
        print(f"{Path(model).name}: {model_of(p).__name__}, {sum(v.size for v in p.values()) / 1e6:.1f}M weights, "
              f"{'GPU' if device == 'cuda' else f'{jobs} processes'}")
        if device == "cuda":
            run = gpu_runner(p, "--half" in a, "--sizes-vary" not in a)
        elif jobs > 1:
            pool = multiprocessing.Pool(jobs, _start, (model,))
            run = lambda js: pool.imap_unordered(_patch, js)   # noqa: E731
        else:
            _start(model)
            run = lambda js: map(_patch, js)   # noqa: E731
    for f in pngs:
        t = time.perf_counter()
        im = Image.open(f).convert("RGB")
        if model == "lanczos":
            im.resize((im.width * 4, im.height * 4), Image.LANCZOS).save(out / f.name)
        else:
            x = np.asarray(im, np.float32).transpose(2, 0, 1) / 255.0
            y = upscale(x, run, tile, pad)
            Image.fromarray((np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8).transpose(1, 2, 0)).save(out / f.name)
        print(f"{f.name}: {im.width} x {im.height} in {time.perf_counter() - t:.0f} s")


if __name__ == "__main__":
    main()

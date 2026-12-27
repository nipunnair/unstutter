# unstutter

**Your phone videos stutter on the TV, but the network and the format are fine? This may be why.**

Many phones and cameras store the sound and the picture of the same moment *megabytes apart* in the file. A simple player
has to jump back and forth over the network to play it. On a TV, a set-top box or an old browser, that can mean stalls.

`unstutter` finds those files and writes copies with sound and picture side by side. Nothing is re-encoded, so there is
no loss of quality and it is about as fast as copying the file.

```
phone:  [picture picture picture picture][sound sound sound sound][picture picture ...
fixed:  [picture][sound][picture][sound][picture][sound][picture][sound][picture] ...
```

📖 **The story behind it:** [Why Your Phone Videos Stutter on the TV (and Why Faststart Doesn't Fix It)](https://nipunnair.hashnode.dev/why-your-phone-videos-stutter-on-the-tv-and-why-faststart-doesn-t-fix-it)

## Results

24 phone and camera videos of 30–120 MB, picked at random from a real photo library, played over HTTP by ffmpeg:

| | Before | After |
|---|---|---|
| Distance between sound and picture (median / worst) | 3.6 MB / 22 MB | 0.2 MB / 0.5 MB |
| Requests the player made (median / worst) | 5 / **361** | 1 / **1** |
| Data sent, compared with the file size (median / worst) | 1.5× / **8.3×** | 1.0× / **1.0×** |

It started with a set-top box that stuttered on home videos. With rearranged copies, it stopped.

## Try it

You need Python 3.11+ and [ffmpeg](https://ffmpeg.org) 6 or newer. There are no other dependencies.

```sh
uv tool install git+https://github.com/nipunnair/unstutter   # or: pipx install git+https://...

unstutter demo test.mp4    # makes a badly laid out test video
unstutter bench test.mp4   # shows the difference
```

```
test.mp4
  original   10.14 MB apart    95 requests  3.21x the file size sent
  fixed       0.00 MB apart     1 requests  1.00x the file size sent
```

## Use it

```sh
unstutter check ~/Videos                              # which files have the problem?
unstutter fix ~/Videos --out ~/Videos-fixed --dry-run
unstutter fix ~/Videos --out ~/Videos-fixed
```

- `check` reads only the file's index, so size hardly matters. Exit code 1 means it found some; `--json` is for scripts.
- `fix` never changes originals. It compares checksums of the compressed sound and picture before keeping a copy.
- Running `fix` again skips what is already done.

### From Python

```sh
pip install git+https://github.com/nipunnair/unstutter
```

```python
from pathlib import Path
from unstutter.fix import fix
from unstutter.layout import inspect

video = Path("holiday.mov")
if inspect(video).scattered:          # raises NotReadable if it is not an ordinary MP4/MOV
    fix(video, Path("fixed/holiday.mov"))   # raises FixFailed; the original is only read
```

`inspect` needs only Python. `fix` needs ffmpeg. This is version 0.1, so names may still change.

## Will it help me?

**Likely**, if a file plays badly over the network but well from a local disk, *and* `check` says `SCATTERED`.

**No**, if the cause is something else: a format the player can't decode, a bit rate too high for the Wi-Fi, or 120/240
frames-a-second slow motion that is too much for the device.

`SCATTERED` means *at risk*, not *broken*. Good players keep separate buffers for sound and picture and cope with it.

## Limits

- MP4 and MOV only. Fragmented MP4 is skipped.
- Copies hold the first video and first audio track. Rotation and recording date are kept, but other phone tags, such as
  camera model or location, may be lost. **Keep your originals.**
- Copies need as much disk space as the files they replace for playback.

## More

- [Why your phone videos stutter](docs/why-videos-stutter.md): the full story, and why media servers don't catch it
- [How it works](docs/how-it-works.md): the measurements and the choices behind them

If you find a player or a phone where this does or doesn't help, please open an issue. A list of affected devices is the
most useful thing this project could collect.

MIT license.

# How it works

## Finding the problem

An MP4 or MOV file has an index (`moov`) and the data itself (`mdat`). The index lists where every chunk of every track
is (`stco`/`co64`, `stsc`), the size of every sample (`stsz`) and its time (`stts`). From those tables `layout.py` works out
the time and position of each picture and each piece of sound, without touching the data.

For each picture it takes the distance in bytes to the sound that starts next. The largest distance is the file's **gap**.
Pictures from before the sound starts or after it ends are ignored: there is nothing to pair them with.

## Choosing the limit

A file is `SCATTERED` when its gap is more than 500 kB, or more than twice its largest picture if that is bigger.

The second part matters. Even a perfectly arranged file has a gap the size of one picture, because the next sound comes after
it. In 24 test videos the largest picture was 0.14–0.50 MB and the gap after fixing was 0.14–0.52 MB. With a fixed limit
of 500 kB, two files were still called scattered after a perfect fix.

The limit is a judgment, not a standard. It separates the two groups well in the files tested so far.

## Fixing it

```sh
ffmpeg -i in.mov -map 0:v:0 -map 0:a:0? -c copy -movflags +faststart out.mov
```

`-c copy` moves the compressed data without decoding it, and ffmpeg writes the tracks in time order. `+faststart` puts the index
first. For a single file you can run just that. The tool adds:

- finding which files need it
- comparing SHA-256 checksums of both compressed streams before and after (`-f streamhash`), as ffmpeg reads them
- checking that the new layout really is better
- writing to a temporary file first, so that a stopped run leaves no half-finished copy
- the `hvc1` tag for HEVC, which Apple players need

The first or last few hundredths of a second of sound that the original marks as "do not play" may be left out of the copy.

## Measuring it

`unstutter bench` starts a small web server on your computer and plays the file with ffmpeg. It counts HTTP requests and bytes
sent. ffmpeg reads both tracks over one connection, as many simple players do. Your player may do better or worse, so
treat the numbers as a comparison of two layouts and not as a prediction for a device.

## Serving fixed copies automatically

Media servers could do this when a file is first played: check the index, and if it is scattered, make the copy and serve that.
In a home setup on a Raspberry Pi 5 this took a second or two for typical clips and one to two minutes for files of 1–2 GB,
so large files are better prepared in advance.

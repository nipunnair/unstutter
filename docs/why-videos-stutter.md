# Why your phone videos stutter on the TV (and why "faststart" doesn't fix it)

I built a small video portal for an old set-top box. Films played well. My own phone videos stuttered, over the same network
and from the same disk, even though the box can decode them and their bit rate was modest.

The usual advice didn't explain it. The codec was right. The index was already at the front in the files I tested. What differed
was something I had not seen any media server check: **where in the file the sound is stored**.

## One file, two streams

A video file holds a stream of pictures and a stream of sound. To play a moment you need both. A well-arranged file weaves them:

```
[picture][sound][picture][sound][picture][sound]
```

A phone writes while it records, and saves large blocks instead:

```
[picture picture picture picture picture][sound sound sound sound sound]
```

In my library the two halves of a moment were typically **3.6 MB apart**, and 22 MB in the worst case of 24.

On a phone this costs nothing, because flash storage jumps instantly. Over a network, each jump can be a new HTTP request. A
player with one connection and a small buffer reads some picture, jumps ahead for the sound, jumps back, and so on. Each jump
throws away data that was already on its way.

## Measuring it

I played 24 random home videos through a small web server that counts requests, with ffmpeg as the player:

| | Original | Rearranged |
|---|---|---|
| Requests (median / worst) | 5 / 361 | 1 / 1 |
| Data sent vs. file size (median / worst) | 1.5× / 8.3× | 1.0× / 1.0× |

In the worst case, the server sent more than eight times the size of the file. The picture and sound were identical in
both versions: only their order changed.

## Isn't this what faststart is for?

No. `faststart` moves the *index* to the front so that playback can **begin** quickly. It is often confused with interleaving
because the same ffmpeg command usually does both. A file can have its index first and still have its sound megabytes away from
its picture. In that case starting is quick and *continuing* is the problem.

## Why isn't this solved already?

Interleaving itself is old and well known.
[Apple's QuickTime documentation](https://developer.apple.com/documentation/quicktime-file-format/interleaving_movie_data)
recommends it for the best playback, and ffmpeg does it whenever it rewrites a file. I think the problem survives because it falls between everyone's
responsibilities:

- **The file is valid.** Phones follow the format. No error is ever reported.
- **Good players hide it.** They keep separate buffers or connections for sound and picture, so most people never see it.
- **Media servers ask a different question.** They check whether the device supports the format. In December 2026,
  Immich's check for repackaging a video looks at the container and whether it is fragmented, and Jellyfin's list of reasons to
  convert covers things like codec, bit rate, resolution and container. Neither looks at layout, so the file is sent as it is.
- **The usual workaround hides the cause.** Forcing the server to transcode "fixes" it, because transcoding rewrites the file in a
  good order. People conclude the codec was to blame, and pay with quality and processor time.

## The fix

The fix is to copy the file with its contents in a better order. Nothing is re-encoded:

```sh
ffmpeg -i in.mov -map 0:v:0 -map 0:a:0? -c copy -movflags +faststart out.mov
```

The harder part is knowing *which* files need it. [`unstutter`](../README.md) reads just the index of each file to find out, writes
fixed copies, and checks that sound and picture came through unchanged.

## What this does not prove

- ffmpeg is one player. The request counts show that the layout matters, not how your TV behaves.
- My evidence on a real device is one set-top box and one household's videos.
- Plenty of stutter has other causes: unsupported codecs, slow Wi-Fi, or slow-motion video at 120 or 240 frames a second.

That is why the most useful contribution is a report. Run `unstutter check` on a video that stutters and tell us the phone, the
player, and whether the fixed copy helped.

## An idea for media servers

The check costs one read of the index and could run at import, next to the codec check. If the gap is large, repackage the
file, just as is already done for unsupported containers. No transcoding is needed.

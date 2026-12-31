# HandsFree

Move a cursor by tilting your phone, dictate a sentence or swipe in front
of a webcam to go back a page. The [iPhone](ios/README.md) and
[Android](android/README.md) apps share a Python desktop server.

HandsFree started as a team project at Hello World. I worked on the iPhone
motion and speech controls. Later I worked on a problem in the desktop
detector. **What should count as a swipe when the fingertips leave the frame?**

[Try the interactive example](https://pmn123.github.io/#handsfree) · [Replay a recording](#replay-a-recording) · [Set up a phone](docs/SETUP.md)

![A recorded two-finger flick with its landmark trail and the resulting tab change](docs/images/swipes.png)

## Following a hand through a swipe

The [first detector](server/recognizer.py) looks for a hand pose, then
checks how it moves. A fast swipe can blur the fingers or crop them out of
view. I added two ways to follow the movement when that happens.

1. [Track the knuckles](server/sweeps.py). Four knuckles moving sideways
   together can still trace a swipe when the fingertips disappear.
2. [Check optical flow](server/optical_flow.py). If the pose breaks up,
   image motion can help connect the observations. The detector still
   needs to see an open or edge-on hand, including at the end.

On the same 124 recorded swipes, I counted a pass only when the detector
issued one command in the right direction. The source provided frames
without a frame rate, so I replayed them at 15 and 30 fps.

| 15 fps replay | Correct swipes |
| --- | ---: |
| Earlier detector | 54 / 124 |
| Updated detector with optical flow disabled | 95 / 124 |
| Updated detector with optical flow enabled | 105 / 124 |

At 30 fps the full detector got **100 of 124**. These clips were reused
during development. The [December benchmark](docs/VIDEO_TESTS.md#how-recognition-changed)
compares two versions on the same inputs.

False triggers matter here. At 15 fps both versions scrolled three times on
the [same stop gesture](docs/video/sequence-results.csv). The other 174
control clips stayed quiet. On a [separate set of signing videos](docs/VIDEO_TESTS.md#signing-as-a-separate-control),
the updated detector issued unwanted commands on 35 of 174 clips with
default settings. Start in Preview before trying live input.

## Replay a recording

Clone or download the repo and open these files from the local copy in a
browser that plays H.264. The viewers use saved measurements and never
request camera access.

- Open `desktop/replay.html`, choose **Swipes** and step through the video
  with the arrow keys. Turn **Landmarks** off to see the original frames.
- Open `desktop/results.html` and select **51 recovered**. Pick a row to
  compare the commands and their timestamps.

## Run the desktop app

On macOS or X11 Linux with Python 3.11, run these commands from the repo
root. Setup installs the dependencies and downloads the hand tracker.

```sh
./setup.sh --test
.handsfree/bin/python -m pytest -q
.handsfree/bin/python server/server.py --open-panel
```

This starts a local Preview. See the [setup guide](docs/SETUP.md) for
Windows, phone pairing, gesture controls and what changes in Live mode.
The [gesture tests](tests/test_gestures.py) include a dropped frame while
a fist is held. Losing sight of the hand must not count as a release.

[Protocol](PROTOCOL.md) · [Device coverage](docs/COMPATIBILITY.md) · [Original team write-up](docs/history/Hands_Free_Devpost_Description.md) · [Early plans](docs/history/)

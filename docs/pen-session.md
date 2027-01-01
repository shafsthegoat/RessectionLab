# One pen session at the desk

About ten minutes with the phone, the paper and Pen A. Everything records itself.
The [launcher and scorer](../scripts/pen_session.py) keep the camera pictures, every
pen row, the whole engine take and the words on the pen card, so a failure can be
run again. Recordings stay on the recording drive.

## Before

Mount the phone over the paper as usual, connected by USB, and connect the drive.
Close other heavy apps. In a terminal at the repository root:

```sh
.venv/bin/python -m scripts.pen_session start --trial
```

## The trial, one minute

1. Choose the phone under **Camera** and allow access.
2. Choose **Next · Desk frame** with the board flat and NEAR toward you.
3. Choose **Next · Pen tips**. Rest the tip in the ring until **Tip check · Passed**.
4. Once the head is open, choose **Pick place on head** and click the scalp.
5. Hold the pen 3–5 cm above the paper and choose **Equip Scalpel**. The button
   **Stop recording** shows that the recording has begun. Leave it alone.
6. Make one cut, lift, and quit the app. Wait for *Saved* and the check.
   It should say *The recorded pictures give exactly the same pen*. If it says
   **NOT reproduced**, stop there.

## The session, five minutes

Run `.venv/bin/python -m scripts.pen_session start` and repeat steps 1 to 5. Then:

1. Three slow cuts, about 3 cm on the paper in three seconds each. Lift between them.
2. Three fast cuts of the same length, one second each.
3. Press the blade into the tissue and hold still for 20 seconds.
4. Still in the tissue, cover the cube with your hand for a second. The card says
   **Tracking lost**. Uncover it and carry on.
5. Lift clear. Under **Tools & settings → 3D tool tray** click **Tumor forceps**.
   Move them over the skin. Then choose **Scalpel** and make one more cut.
6. Cut freely until five minutes have passed. Lift, then quit the app.
   Saving takes about a minute. You can leave when the terminal says so.

**If the instrument stops following:** lift the pen straight up, keep it in view and
note the time on the clock. Wait ten seconds before you do anything else. If it
stays stuck, choose **Withdraw**. Do not restart. That moment is what we need.

## The same with the original blade balance, three minutes

Run `.venv/bin/python -m scripts.pen_session start --blade 1` and do steps 1 to 3.

## Camera to screen, two minutes

Run `.venv/bin/python -m scripts.pen_session delay`. Turn the phone to the screen so
that it sees all three square markers, and leave it still. The page measures three times
and closes. Press Escape to give up.

## What is scored

`.venv/bin/python -m scripts.pen_session score RUN` replays the take to its digest first.
It lists cuts connected along their line, failed lifts (load a second after the pen
is clear), refusals, lockouts, the longest time with a loaded tool and the engine
behind, the worst ten seconds of ticks, and frames where the pen card disagreed
with the engine.

The [delay test](../tracker/resectionlab_tracker/delay.py) finds the time from a page's
animation frame to the camera's time stamp of that picture: window server, display and
half the exposure. Camera stamp to pen row and pen row to finished picture come from the
session itself. Together they close the loop. Counted twice: the few milliseconds in
which the marker page draws itself. Left out: the lag of the pen filter, measured
separately at 21.9 ms at 30 mm/s. A camera in step with the display leaves
an uncertainty of half a display frame.

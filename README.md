# peakapps-ugc-studio

Talking-character vertical videos (1080x1920) for Peak Apps, made entirely on GitHub Actions.

A spec in `specs/<app>/<id>.json` lists what the character says, one line at a time, with a gesture and the footage to
show (full-frame `bg` or a floating `card`). The `render` workflow turns every spec without a release into a video:

1. `tools/build.py`: footage clips, the spoken lines (Kokoro, Apache-2.0) with word times, mouth shapes (Rhubarb Lip
   Sync, MIT), a pop for every word that lands on screen and a whoosh for every clip, loudness -14 LUFS, `props.json`.
2. `remotion/Talk.tsx`: the character (`Mascot.tsx`), the words as they are spoken, the footage, the end card.
3. A release named after the spec id with the mp4 and a frame sheet:
   `https://github.com/dorukctnn-rgb/peakapps-ugc-studio/releases/download/<id>/<id>.mp4`

New video: add a spec and push. Re-render one: run the workflow with `only = <id>`.

Rules for every spec: only claims the app's own store page or site makes (list them under `claims`), real footage of the
product, no music, and no wording about how the video or the voice was made.

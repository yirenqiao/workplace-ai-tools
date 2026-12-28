# How the introduction videos are made

Every screen is a recording of the running software. No mock-ups are used.
The recording (`film.py`, `stills.py`), the structure (`template.html`) and the words (`lines.json`, `text.json`) of each application are in its `video` folder.

```bash
APP=apps/02-helpdesk/video      # the others have the same form: apps/01-localmind/video, apps/03-shirubase/video, apps/04-insightdesk/video, apps/05-macrorescue/video, apps/06-invoicelantern/video, apps/07-answerlantern/video, apps/08-breachlantern/video, apps/10-flowforge/video, apps/11-pulsewatch/video, apps/12-agentgate/video, apps/13-stratadb/video, apps/14-chartlantern/video
WORK=/tmp/film
mkdir -p $WORK/raw $WORK/audio $WORK/proj $WORK/out
python $APP/film.py $WORK                                    # the application has to be running, with a model and the sample data
python scripts/video/voice.py $APP $WORK                     # VOICEVOX has to be running
curl -L -o $WORK/gsap.min.js https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js
npx hyperframes@0.10.61 init $WORK/proj --example=blank --non-interactive --skip-skills
python scripts/video/build.py $APP $WORK ja zh en
(cd $WORK/film_ja && npx hyperframes@0.10.61 render -o $WORK/out/ja.mp4 -f 30 -q delivery)
python scripts/video/cover.py $APP $WORK "HelpDesk AI" insight.png
```

For LocalMind, run `stills.py` after `film.py`. The Japanese voice is `VOICEVOX:九州そら` (VOICEVOX: Kyushu Sora).

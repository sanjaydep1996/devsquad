# How the Swarm's robots and city were made

The scripts behind the files in `devsquad/web/swarm/`. They're run by hand and DevSquad doesn't need them. They run in Python with `bpy` (Blender as a Python module), `numpy`, `Pillow` and `OpenEXR`.

Everything they read and write is in one work folder: `SWARM_WORK` from the environment, or `work/` beside the scripts. They're run from inside the work folder. Start in the project's folder:

```
SCRIPTS="$PWD/tools/swarm/blender"
mkdir -p "${SWARM_WORK:-$SCRIPTS/work}" && cd "${SWARM_WORK:-$SCRIPTS/work}"
export SWARM_WORK="$PWD"
mkdir -p web out
python3 "$SCRIPTS/robot.py" 3
```

First put [MakeHuman](https://github.com/makehumancommunity/makehuman)'s body (CC0) into the work folder as `human/`: `base.obj`, `default.mhskel`, `default_weights.mhw` and the shapes in `t/*.target`.

Each step below is run like the last line above: `python3 "$SCRIPTS/..."`.

| Order | Step | Run |
| --- | --- | --- |
| 1 | Human body to armoured robot, 856,000 faces, about half a minute (`body.py` reads the body, `look.py` holds colours and parts) | `robot.py 3` |
| 2 | Fine surface detail into pictures | `bake.py normal 2048`, `bake.py mask 2048`, `bake.py ao 2048` |
| 3 | Lighter robots for the swarm and for close-ups | `lod.py far 2300 .22`, `lod.py near 46000 .5 3` |
| 4 | Poses, with hands that land exactly on the ankles above | `pose.py` |
| 5 | The robots packed for the browser, into `web/` | `pack.py web` |
| 6 | The giant and the giant hand: where robots hold on, and the giant's hair | `shapes.py` |
| 7 | City, office, sky and light, rendered with Cycles | `city.py pano\|light\|facade WIDTH SAMPLES out/NAME.exr` |
| 8 | Those renders to the page's pictures (`grade.py` holds the haze and tone) | `develop.py facade out/facade.exr web/facade.webp 2048 84`, `develop.py pano out/pano.exr web/pano.webp 4096 80`, `develop.py light out/light.exr web/light.webp MAXWIDTH QUALITY` |

The new files are then in `web/` inside the work folder. Copy them over the ones in `devsquad/web/swarm/`.

To look at a robot on the way: `preview.py VIEW OUT.png [AGENT]` after step 1, and `posed.py poses OUT.png` after step 4.

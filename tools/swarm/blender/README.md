# How the Swarm's robots and city were made

The scripts behind the files in `devsquad/web/swarm/`. They're run by hand and DevSquad doesn't need them. They run in Python with `bpy` (Blender as a Python module), `numpy`, `Pillow` and `OpenEXR`.

Everything they read and write is in one work folder: `SWARM_WORK` from the environment, or `work/` beside the scripts. Run them from inside it:

```
mkdir -p tools/swarm/blender/work/web && cd tools/swarm/blender/work
python3 ../robot.py 3
```

First put [MakeHuman](https://github.com/makehumancommunity/makehuman)'s body (CC0) into the work folder as `human/`: `base.obj`, `default.mhskel`, `default_weights.mhw` and the shapes in `t/*.target`.

| Order | Step | Run |
| --- | --- | --- |
| 1 | Human body to armoured robot, 856,000 faces (`body.py` reads the body, `look.py` holds colours and parts) | `robot.py 3` |
| 2 | Fine surface detail into pictures | `bake.py normal SIZE`, `bake.py mask SIZE`, `bake.py ao SIZE` |
| 3 | Lighter robots for close-ups and for the swarm | `lod.py near TRIANGLES DETAIL`, `lod.py far TRIANGLES DETAIL` |
| 4 | Poses, with hands that land exactly on the ankles above | `pose.py` |
| 5 | The robots packed for the browser, into `web/` | `pack.py web` |
| 6 | The giant and the giant hand: where robots hold on, and the giant's hair | `shapes.py` |
| 7 | City, office, sky and light, rendered with Cycles | `city.py pano\|light\|facade WIDTH SAMPLES OUT.exr` |
| 8 | Those renders to the page's pictures (`grade.py` holds the haze and tone) | `develop.py pano\|light\|facade IN.exr web/NAME.webp MAXWIDTH QUALITY` |

The new files are then in `web/` inside the work folder. Copy them over the ones in `devsquad/web/swarm/`.

To look at a robot on the way: `preview.py VIEW OUT.png [AGENT]` after step 1, and `posed.py poses OUT.png` after step 4. `board.py` draws a design board and isn't part of making the page: it needs `out/board0.json` and `out/board1.json`, which aren't made here.

# The Great Egg-scape — One Image: The Fridge at 3 A.M.

[![make.fun bounty](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![rank](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/haidildariell/fridge-3am-v1/rank.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![reward](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/haidildariell/fridge-3am-v1/reward.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)

Bounty: https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d

3 A.M. inside the fridge. The milk guard is asleep on duty, the cheese is
barely awake, and five eggs are tiptoeing out of their carton toward the
crack of light at the door — the leader in a red bandana with a bindle over
his shoulder, one of them shushing the rest, the last one still climbing out.

## How it works

`main.py` is a pure-stdlib Python renderer (no third-party modules). It draws
the scene with hand-rolled primitives (rounded rects, ellipses, polygons,
thick lines, radial glows) on a 2048x2048 framebuffer, box-downsamples to
1024x1024 for smooth edges, and writes `/output/entry.png` with its own PNG
encoder (zlib + struct). Fully deterministic: identical bytes every run.

Run it with:

```
python3 main.py
```

# Skyreef

Explore a 128 × 48 × 128 archipelago, carve through the hills and build with eight unlimited materials. Follow the gold diamonds on the compass. Each arch has one glowing sunstone on its pedestal. Mine all three and keep building.

## Play

Open [Skyreef.html](../../target/skyreef/Skyreef.html) in a browser with WebGL 2. The built file includes its code, font and licenses and works offline. Click **Click to explore**. If the browser declines mouse capture, drag to look and click without dragging to edit.

| Action | Controls |
|---|---|
| Move and look | WASD and mouse or arrow keys |
| Jump or run | Space or Shift |
| Fly | F toggles flight, Space rises and Shift descends |
| Mine or place | Left or right mouse button, or Q or E |
| Choose material | 1–8, scroll wheel or palette |
| Undo | Z reverses up to 128 edits in the current session |
| Return to the meadow | R |
| Pause and view controls | Esc or H |
| Toggle sound | M |

On a touchscreen, tap to start, drag the view, and use the movement and action buttons. Tap **Fly** again to land.

This is a single-player creative sandbox with a fixed seed. The world has boundaries and an unbreakable bottom layer. Aim within seven blocks to edit. Progress, block changes and location save to browser storage when available. Keep the file in the same location and use the same browser profile. Private browsing and local-file storage restrictions can limit persistence.

## Build from the repository root

```sh
make rebuild
python3 -B games/skyreef/build.py
```

The build needs the repository's [self-hosting prerequisites](../../docs/SELF_HOSTING.md). The game packager uses Python's standard library. The HTML in this source directory is a template. The runnable file and guest binaries land in `target/skyreef/`.

- [game.bfc](game.bfc) defines the terrain, subterranean passages, plants, arches, fixed-point movement, collisions, block picking and edit rules. The game runs at 60 simulation steps per second.
- [build.py](build.py) requires matching self-built compiler generations. It uses that guest to compile the [original tracer](../../examples/raytracer.wire.json) and the linked game, requires byte equality with the independent host assembler and checks all 12 imported node IDs. It runs three tracer tests and six game tests. The original ASCII preview needs output permission. The game is pure.
- [browser.py](browser.py) translates the inspected guest-built binary's instruction subset to JavaScript ahead of time. Integer operations use BigInt. Guest assertions, contracts and decreasing measures run in the browser too. This adapter is specific to the game's pure operations and data types. These are execution checks, with no general equivalence or totality proof.
- [world.js](world.js) stores the voxel bytes. [play.js](play.js) handles input, sound, saves and the fixed-step loop. [render.js](render.js) uses the tracer's perspective and sky colors, plus a WebGL 2 grid traversal for the live image, shadows and reflections. The original sphere and plane intersections do not handle voxel terrain.

## Check the playable file

With Node.js, Playwright and its Chromium browsers installed, run the following from the repository root.

```sh
node games/skyreef/test.cjs --chromium
node games/skyreef/test.cjs
```

These exercise the full browser and the headless shell with software WebGL, respectively. The test checks launch without network requests, mouse input, flight, editing, undo, save restoration, all three sunstones, collision and swimming. It positions the player at each pedestal to check collection. It also exercises the touch controls in emulation and saves screenshots under `target/skyreef/`.

[Attempt counts](attempts.json) include failed source revisions, with [reverse diffs](revisions.diff) from the final source back to the first. They measure visible BAIFAI source with o200k_base. Provider totals are unavailable. The [evolution ledger](../../evolution/ITERATIONS.md) records the resulting language proposals.

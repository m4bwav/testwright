# Game tests

## Unity play mode
- `[UnityTest]` IEnumerator tests yield frames (`yield return null`, `WaitForSeconds`); load scenes with `SceneManager.LoadSceneAsync`; use `[UnitySetUp]` and `[UnityTearDown]`.
- Input: derive from `InputTestFixture`, `InputSystem.AddDevice<Keyboard>()`, then `Press`, `Release`, `PressAndRelease`, `Set`. Add com.unity.inputsystem to `testables` in the manifest; register custom layouts in setup. https://docs.unity3d.com/Packages/com.unity.inputsystem@1.20/manual/Testing.html (checked 2026-11-21).

## Seed replays
Route all randomness through one seeded RNG (System.Random, Unity.Mathematics.Random, Luau `Random.new`) with a fixed timestep. A replay test feeds the same seed and recorded inputs and asserts the same state hash. Log the seed on every failure.

## Save/load round trips
1. Build a state (seeded or property-based), save, load, compare (deep equality or a Verify snapshot of the saved form).
2. Keep one golden save file per shipped save version and test that each still loads (migration).

## Bot playthroughs
A scripted or random-walk bot drives input or a game command API for N minutes and fails on any exception in the log, no progress within a time limit (softlock), or frame rate under a floor. Record the seed. Hand the log to logwright (`lgw.py query <log> --grind`) and its proposals to grindwright. Start with scripted bots; ML-Agents is heavy.

## Flow tables
<!-- harvestwright: kevintngo-statechart-art https://github.com/kevintngo/statechart-art tier - 2026-11-28 -->
A bot can miss a softlock that needs one rare event at the right moment. For a flow small enough to declare (quest or dialogue flags, a turn or phase machine, a screen flow, save states), write it as a guard/effect table and walk every state: `TW model flow.json --mermaid flow.mmd`. The table holds `vars` (name and allowed values), `init`, `actions` (`name`, `when`, `set`), `rules` (`name`, `holds`), and optionally `final` and `view` (`when` and `name` rows that fold states into chart states). It reports states and steps reached, deadlocks, actions that never fire, values never reached, and the shortest path to each broken rule; exit 1 on a break. Example: `tests/fixtures/model_bug.json`.

A checked table proves nothing about code that does not follow it. Either the game or page runs from the same table (load the JSON, apply `when` and `set`), or a differential test walks the real implementation the same way and fails unless states, steps and shortest paths match the table's.

## Tour per build
A build someone will play, record or review ships a TOUR.md beside the executable: numbered stops (`### N. Name`), one per change or feature worth seeing, each with `- Set it up:` (a debug-menu button or console line that sets the whole state: place, time, quest step, party, cheats), `- Keys:` and `- Look at:` (what should be true on screen). Start with a "back to normal" line that undoes cheats. Generate it from the same stop list the debug menu reads, so the doc, the buttons and a headless run of every stop (a yes/NO count per stop, flaky ones logged) cannot drift. Lint it with releasewright (`rw.py tour <repo> --version <v>`).

## Roblox
Jest Roblox specs for modules; round-trip DataStore code against a fake store; see luau.md.

# Game tests
<!-- harvestwright: post-1y8ftyn https://www.reddit.com/r/ClaudeGameDev/comments/1y8ftyn/what_ive_learned_making_games_with_ai_coding/ tier - 2026-11-29 (determinism traps, benchmarks) -->

## Unity play mode
- `[UnityTest]` IEnumerator tests yield frames (`yield return null`, `WaitForSeconds`); load scenes with `SceneManager.LoadSceneAsync`; use `[UnitySetUp]` and `[UnityTearDown]`.
- Input: derive from `InputTestFixture`, `InputSystem.AddDevice<Keyboard>()`, then `Press`, `Release`, `PressAndRelease`, `Set`. Add com.unity.inputsystem to `testables` in the manifest; register custom layouts in setup. https://docs.unity3d.com/Packages/com.unity.inputsystem@1.20/manual/Testing.html (checked 2026-11-21).

## Seed replays
Route all randomness through one seeded RNG (System.Random, Unity.Mathematics.Random, Luau `Random.new`) with a fixed timestep. A replay test feeds the same seed and recorded inputs and asserts the same state hash. Log the seed on every failure.

### Determinism traps
<!-- harvestwright: 
- Gameplay draws from seeded generators only; rendering and effects may use unseeded random, gameplay never.
- A new roll inserted mid-sequence shifts every later draw, so every replay and golden changes. Add new rolls at the end or give the system its own generator.
- State that outlives "new game" (a module timer, a cached weather) makes runs differ. Give each module a reset hook and keep one test that plays a busy game, starts two new games and fails unless their state hashes match.
- Tests and tools call the game's one step function. A harness with its own copy of the loop passes on the old rule.
- Saved fields, settings and network events come from one table the code reads; a test fails when a field is missing from it. Hand-kept second lists drift.
- To fingerprint a refactor that should change nothing, hash every test's final world state before and after; every hash must match.
- A test that sets the outcome (enemy HP to 0) cannot see what the outcome causes (allies joining the fight). Play the fight out and count who did what.

## Save/load round trips
1. Build a state (seeded or property-based), save, load, compare (deep equality or a Verify snapshot of the saved form).
2. Keep one golden save file per shipped save version and test that each still loads (migration).
3. Test the other direction too: give this build a save with a version one higher and a field it does not know. Players get there with cloud saves on two computers, by leaving a beta, or with an old tab still open. The build says that the save is from a newer version and leaves the file as it is. If it starts a new game, or loads the save and writes it back without the unknown field, the next autosave destroys progress.

## Bot playthroughs
A scripted or random-walk bot drives input or a game command API for N minutes and fails on any exception in the log, no progress within a time limit (softlock), or frame rate under a floor. Record the seed. Hand the log to logwright (`lgw.py query <log> --grind`) and its proposals to grindwright. Start with scripted bots; ML-Agents is heavy.

Test hooks and command APIs refuse what they do not know. A name, field or number the game cannot use is an error that lists the valid ones, never a quiet no-op and never a fallback to some other action: bots and `--eval` strings get no type check, so a typo otherwise reads as a game bug or a pass. Add one test that sends a wrong name and expects the error. A command whose own work failed (a load that was caught and logged) must not return success either. <!-- harvestwright: openroom https://github.com/MiniMax-AI/OpenRoom tier - 2026-12-22 -->

## Benchmarks that mean something
- Interleave A and B runs (old, new, old, new) at a fixed resolution on the dedicated GPU; never "old this morning, new tonight", and not while other jobs run. Run A against A first: a gap smaller than the spread between runs of the same build is no difference (one developer's laptop spread about 2 ms). `TW perf --cmd "<bench> {}" --base REF` takes the turns, counts the spread and stops when it is enough.
- Heat changes the numbers. Log the GPU temperature (and clock, where the tool gives it) with every run, and wait for it to drop back to its starting value before the next one: one laptop GPU at about 75 C throttled and doubled frame times. A run taken hot is rerun, not averaged in.
- Report the worst frames (p99, max) beside the mean; players feel the hitch.
- First-use costs (shader compiles, asset builds) hide behind caches: start each run with a fresh browser profile or cleared shader cache, or a stutter shows in 2 runs of 24 instead of all of them.
- Measure arriving and staying apart: the frames right after a scene change include building it.
- Pace a bench route by the clock, not by frame counts (60 frames is a quarter second at 240 Hz), and let the display pace frames; frames pushed as fast as possible overstate stutters.
- Write `exercised_<thing>` counts into the metrics so `TW perf` fails a bench that never ran the feature.
- Noise floor for simulations: repeat runs by seed, then add one extra random roll at a set moment and nothing else. A difference smaller than that nudge's effect is chance, not the change.
- Name the cause from a frame trace before choosing a fix; plausible suspects are often wrong (a driver recompiling a shader variant because of a vertex attribute type, not the game's code).

## Flow tables
<!-- harvestwright: kevintngo-statechart-art https://github.com/kevintngo/statechart-art tier - 2026-11-28 -->
A bot can miss a softlock that needs one rare event at the right moment. For a flow small enough to declare (quest or dialogue flags, a turn or phase machine, a screen flow, save states), write it as a guard/effect table and walk every state: `TW model flow.json --mermaid flow.mmd`. The table holds `vars` (name and allowed values), `init`, `actions` (`name`, `when`, `set`), `rules` (`name`, `holds`), and optionally `final` and `view` (`when` and `name` rows that fold states into chart states). It reports states and steps reached, deadlocks, actions that never fire, values never reached, and the shortest path to each broken rule; exit 1 on a break. Example: `tests/fixtures/model_bug.json`.

<!-- harvestwright: x-addyosmani https://x.com/addyosmani tier - 2026-12-22 (--mutants, replay the path in the product) -->
When every rule holds, check that the rules can fail: `TW model flow.json --mutants` drops one guard part or one effect at a time and walks again. `NEVER BROKEN <rule>` means every walk covered all it could reach inside `vars` and no single drop broke that rule. `NOT SETTLED <rule>` means a walk was cut short, so nothing is known: raise `--max-states` or shrink the table. Treat `NEVER BROKEN` as a hint to look, not a verdict. The table may never record the bad thing (a serve step that always writes `'fresh'` can never serve an old cup; write what happens, not what should). But a sound rule is named too when two guards protect it, when only a wrong value (not a missing one) would break it, or when it breaks only far outside `vars`: out there the walk stops after 1,000 states or at values about 1,000 times larger than those in `vars`, and skips a rule or action it cannot compute. A guard that `SURVIVED` may just be one no rule speaks about. The command cannot judge whether the rules say what you meant; read them aloud in plain words. When a rule breaks, replay the shortest path in the real product before fixing anything: the table can be wrong too.

A checked table proves nothing about code that does not follow it. Either the game or page runs from the same table (load the JSON, apply `when` and `set`), or a differential test walks the real implementation the same way and fails unless states, steps and shortest paths match the table's.

## Tour per build
A build someone will play, record or review ships a TOUR.md beside the executable: numbered stops (`### N. Name`), one per change or feature worth seeing, each with `- Set it up:` (a debug-menu button or console line that sets the whole state: place, time, quest step, party, cheats), `- Keys:` and `- Look at:` (what should be true on screen). Start with a "back to normal" line that undoes cheats. Generate it from the same stop list the debug menu reads, so the doc, the buttons and a headless run of every stop (a yes/NO count per stop, flaky ones logged) cannot drift. Lint it with releasewright (`rw.py tour <repo> --version <v>`).

## Roblox
Jest Roblox specs for modules; round-trip DataStore code against a fake store; see luau.md.

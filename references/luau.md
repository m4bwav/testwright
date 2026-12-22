# Roblox Luau

`TW run` does not run Luau. Pick a route:

- Jest Roblox (https://github.com/Roblox/jest-roblox, MIT; Wally `roblox/jest`): the public home of Roblox's port of Jest 27. `runCLI(root, {ci = true}, {root}):awaitStatus()` gives a status and a result with `results.success`; print the results as JSON to a file. It runs in Studio or through Open Cloud Luau execution, so CI needs no Studio. Settings live in `jest.config.lua`. https://roblox.github.io/jest-roblox/ (checked 2026-12-21). The community jsdotlua/jest-lua has had no push since 2024-12: move to `roblox/jest`.
- TestEZ (https://github.com/Roblox/TestEZ): archived by Roblox; only for suites that already use it. Walk the results tree for Success, Failure and Skipped and print a summary.
- CI without Studio: the Open Cloud Luau Execution API runs a script against a place version with the full DataModel; 5 minute limit, 10 tasks at once per place, scope `universe.place.luau-execution-session:write`. https://create.roblox.com/docs/cloud/reference/features/luau-execution (checked 2026-12-21). The API key is the owner's to create; never make one.
- Lune runs pure-logic modules only (no engine APIs).
- Seeded randomness: `Random.new(seed)`, log the seed on failure. Mutation: hand mutants. roblox-agent covers Studio and Rojo.

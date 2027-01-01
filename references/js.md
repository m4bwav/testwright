# TypeScript / npm (Vitest, Jest)

- Vitest: `npx vitest run --reporter=json --outputFile=out/vitest.json` (add `--reporter=junit` as a second reporter if CI wants JUnit). Retries `--retry=2`. Coverage `--coverage.enabled --coverage.provider=v8 --coverage.reporter=lcov` gives `coverage/lcov.info` for `TW changed`.
- Vitest 5 (Node 22.12+, Vite 6.4+): the json and junit reporters write to `.vitest/json/output.json` and `.vitest/junit/output.xml` when no `--outputFile` is given, no longer to stdout, so a pipe gets nothing. `-t` matches names joined with ` > ` (`-t 'math > adds'`). `clearMocks` is on by default: a test that counts calls made in a setup file or an earlier test now fails, and that count was the bug. https://vitest.dev/guide/migration (checked 2026-12-21).
- Jest: `npx jest --json --outputFile=out/jest.json`; coverage `--coverage --coverageReporters=lcov`; retries `jest.retryTimes(n)` in the test file.
- A test whose assertions sit in a callback or loop that never runs passes: `expect.hasAssertions()` as its first line fails it, and Vitest does that for every test with `expect: { requireAssertions: true }` in the config (only `expect` counts, not `assert`). Checked in both projects' documentation on 2026-12-23.
- Tests that lean on their order: `npx vitest run --sequence.shuffle --sequence.seed=1` or `npx jest --randomize --seed=1`, with a few seeds, and one file by itself. The seed brings the same order back. (`TW order` is for pytest.)
- `TW run` uses these; `TW parse out/vitest.json` reads either JSON.
- Check flags against `npx vitest --help` or `npx jest --help` for the installed version before putting them in CI.
- Characterization: `toMatchSnapshot`, `toMatchFileSnapshot`; update with `-u` only after reading the diff. Property tests: fast-check.
- Browser end-to-end is not this plugin: webapp-testing or Playwright. In a Playwright config set `webServer.reuseExistingServer: false` for agent runs: with `true` (or the common `!process.env.CI`, which is true on your machine) a server left over from an earlier build answers the tests. https://playwright.dev/docs/api/class-testconfig#test-config-web-server (checked 2026-12-22).

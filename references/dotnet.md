# .NET (dotnet test)

- VSTest mode: `dotnet test --logger "trx;LogFileName=r.trx" --results-directory out`, then `TW parse out/r.trx`.
- Microsoft.Testing.Platform (MTP): needs Microsoft.Testing.Extensions.TrxReport. In VSTest mode pass after `--`: `dotnet test -- --report-trx`. On the .NET 10 SDK with global.json `"test": {"runner": "Microsoft.Testing.Platform"}`, use `dotnet test --report-trx`; `--logger` is then an unknown option: exit code 5 and zero tests run (seen 2026-12-21, SDK 10.0.401). So is `--report-trx` when the package is missing. `TW run` reads global.json and picks the flag. In this mode every test project must use MTP. Sources: https://learn.microsoft.com/dotnet/core/testing/unit-testing-with-dotnet-test and https://learn.microsoft.com/dotnet/core/testing/migrating-vstest-microsoft-testing-platform (checked 2026-12-21).
- xUnit v3 on MTP (`<UseMicrosoftTestingPlatformRunner>true</UseMicrosoftTestingPlatformRunner>`): `--report-xunit-trx`, with `--report-xunit-trx-filename` for the name (no path) and `--report-junit` for JUnit XML. xunit.v3 4.x runs on MTP 2 only. https://xunit.net/docs/getting-started/v3/microsoft-testing-platform (checked 2026-12-21).
- Coverage: coverlet.collector `--collect:"XPlat Code Coverage"` gives Cobertura; MTP uses Microsoft.Testing.Extensions.CodeCoverage. Feed the Cobertura file to `TW changed`; reportgenerator merges several files. Check flags with `dotnet test --help` before relying on them.
- Retries: the MTP Retry extension (check its flag on the project), else `TW run --reruns N`.
- Characterization: Verify (`*.verified.*` files committed next to the tests). Property tests: FsCheck or CsCheck.
- Mutation: quality.md.

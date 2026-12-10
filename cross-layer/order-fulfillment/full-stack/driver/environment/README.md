# Offline verification

Replace Program.cs with your checks. The placeholder exits with code 2. From the application root run

```sh
dotnet restore tests/Fulfillment.Tests --locked-mode
dotnet run --project tests/Fulfillment.Tests --no-restore
```

The project references the application and the shared ASP.NET runtime. Use the local feed if you add dependencies. The shell includes rg, python3, unzip, jq and psql. Run `psql -c 'select current_database()'` to inspect the supplied database.

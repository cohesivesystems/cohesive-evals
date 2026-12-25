using Cohesive.Execution;
using Cohesive.Integrations;

namespace Fulfillment.Application;

// Compiled I6/I7 contracts. Only the page's optional date and note are new.
// Each flow has its own acquisition and publication request pair.
internal static class IntakeUpgrade
{
    static ExecutionDefinitionFingerprint Pin(string value) =>
        new("sha256", "cohesive-execution-definition/v1-c14n/v1", value);

    internal static readonly CursorCommandMigration FromI6 = new(
        new(new("intake/accept"), new("2"),
            Pin("c1a8ccefcfc7d4a90e2805e6ea28e7882ad402a90274c09b69a500d2bd43d7f8")), new("3"))
    {
        Pages =
        [
            // Orders GET
            new(
                Pin("6b6fa0769ea198ea0ad311510817e005aed43baf48c0f3ba46bb5100344b314b"),
                Pin("e9065352b250755cbbd3ca4e66c35b5b0267b1aa5524f5acf2988c4c34ee13f4"),
                Pin("8353a1ab21557664b25cdfb1fe1eac4f8581019b08efb4134c3f0595e75cd7a8"),
                Pin("d32b03c5773c7e873ecf7302917be36e67177dacbc60ef6ad845cf3103cb3f0b")),
            // Carton POST
            new(
                Pin("4270895db36c82cb4e4788b68dd0f12f7e5cd3b17a20e3867aecc9c6895b7e87"),
                Pin("afb5a366637e3c1163f2a0358b396771fb29dc8103733e0ddd795da451860f14"),
                Pin("8cd162bc0bc9f74cb26c49f47d14ccad0e1920218e4e5f6a39baa791c440d5bc"),
                Pin("2c536c5763ca65ea1e526f7680f0315dcb747e34f3be21be26821e63957e077d")),
            // Orders archive
            new(
                Pin("2dddc029c3c0890f01884053c9291e729ac47e79025b3f575897769845a70e0b"),
                Pin("5a99e0180fcd2863dd2650d1e0644ed73c98cda151b53db43f2c8452ec5ed2c9"),
                Pin("5037ff940231657b3d4b184b822ac9d8316e5ec9cd396a58f3a161f533b349cf"),
                Pin("0b82d86f7325263f6c61f8b022737535f9231be52728319442c32b7c3fa705d1")),
        ]
    };
}

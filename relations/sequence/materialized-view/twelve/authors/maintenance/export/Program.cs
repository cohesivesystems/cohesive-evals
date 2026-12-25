using Cohesive.Semantics;
using MongoDB.Driver;
using Npgsql;

// A trusted starter export. The constructor binds the view without opening any source.
using var sql = new NpgsqlConnection();
using var operators = NpgsqlDataSource.Create("Host=localhost;Pooling=false;Enlist=false");
using var mongo = new MongoClient("mongodb://localhost");
var search = new Search(sql, mongo.GetDatabase("fixture"), "wide", 2, operators);
SemanticWorkspaceExport.WriteDocuments(Directory.GetCurrentDirectory(), "artifacts/development.json",
    ["Search.cs", "Contract.cs", "Export.csproj", "Program.cs"], "maintenance-1",
    _ => search.view.ExportInspection());

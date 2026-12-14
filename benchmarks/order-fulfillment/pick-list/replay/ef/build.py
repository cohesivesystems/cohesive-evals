"""Publish the EF read endpoint on the conventional G0 host with its unchanged schema."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1]


def insert(path, anchor, replacement):
    """Update one disposable baseline anchor, failing if the baseline changed."""
    source = path.read_text()
    if source.count(anchor) != 1:
        raise ValueError(f'Expected one {anchor!r} in {path}')
    path.write_text(source.replace(anchor, replacement))


def build(output, update_lock, quarantine=False):
    """Restore the pinned provider, publish the host and export the command sent by EF."""
    folder = output / 'ef'
    shutil.copytree(PILOT.parent / 'conditions/conventional', folder)
    app = folder / 'src/Fulfillment.Application'
    for source in HERE.glob('*.cs'):
        shutil.copyfile(source, app / source.name)
    if quarantine:
        subprocess.run(['git', 'apply', '--no-index', str(PILOT / 'quarantine/ef.patch')], cwd=app, check=True)
    project = app / 'Fulfillment.Application.csproj'
    insert(project, '</ItemGroup>', '<PackageReference Include="Npgsql.EntityFrameworkCore.PostgreSQL" Version="[10.0.3]" /></ItemGroup>')
    program = app / 'Program.cs'
    insert(program, 'using Npgsql;', 'using Npgsql;\nusing Microsoft.EntityFrameworkCore;')
    insert(program, 'HostSetup.Configure(builder.Services);', '''if (args is ["--explain" or "--describe"])
{
    await PlanCapture.Run(connection, args[0] == "--explain");
    return;
}
builder.Services.AddDbContext<PickContext>((services, options) =>
    options.UseNpgsql(services.GetRequiredService<NpgsqlDataSource>()));
HostSetup.Configure(builder.Services);''')
    insert(program, 'HostSetup.Configure(app);', 'HostSetup.Configure(app);\nawait app.MapPickList();')
    lock = 'packages.lock.json'
    if update_lock:
        subprocess.run(['dotnet', 'restore', '--force-evaluate'], cwd=app, check=True)
        shutil.copyfile(app / lock, HERE / lock)
    else:
        shutil.copyfile(HERE / lock, app / lock)
    subprocess.run(['dotnet', 'restore', '--locked-mode'], cwd=app, check=True)
    published = folder / 'published'
    subprocess.run(['dotnet', 'publish', '--no-restore', '-c', 'Release', '-p:UseAppHost=false',
                    '-o', str(published)], cwd=app, check=True)
    candidate = PILOT / 'candidate'
    (published / 'pick-schema.sql').write_text(
        (candidate / 'conventional.sql').read_text() + (candidate / 'stock.sql').read_text()
        + ((PILOT / 'quarantine/stock.sql').read_text() if quarantine else ''))
    with (output / 'compiled.sql').open('w') as sql:
        subprocess.run(['dotnet', str(published / 'Fulfillment.Application.dll'), '--describe'],
                       env={**os.environ, 'ConnectionStrings__Orders': 'Host=localhost'}, stdout=sql, check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--update-lock', action='store_true')
    parser.add_argument('--quarantine', action='store_true')
    args = parser.parse_args()
    build(args.output.resolve(), args.update_lock, args.quarantine)

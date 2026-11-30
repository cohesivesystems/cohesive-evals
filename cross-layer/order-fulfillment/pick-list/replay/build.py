"""Build the replay from a copy of the locked Cohesive baseline and export its actual SQL invocation."""
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def build(baseline, output):
    """Replace only the read endpoint on a disposable host, keeping its G0 SDK and source facts."""
    folder = output / 'cohesive'
    shutil.copytree(baseline / 'cohesive', folder, ignore=shutil.ignore_patterns('bin', 'obj', 'published'))
    app = folder / 'src/Fulfillment.Application'
    shutil.copyfile(HERE / 'PickList.cs', app / 'PickList.cs')
    program = app / 'Program.cs'
    anchor = 'var builder = WebApplication.CreateBuilder(args);'
    source = program.read_text()
    if source.count(anchor) != 1:
        raise ValueError('G0 startup changed')
    program.write_text(source.replace(anchor, 'if (args is ["--describe", var directory]) { PickList.Describe(directory); return; }\nif (args is ["--explain"]) { await PickList.Explain(Environment.GetEnvironmentVariable("ConnectionStrings__Orders")!); return; }\n' + anchor))
    published = folder / 'published'
    subprocess.run(['dotnet', 'restore', '--locked-mode'], cwd=app, check=True)
    subprocess.run(['dotnet', 'publish', '--no-restore', '-c', 'Release', '-p:UseAppHost=false',
                    '-o', str(published)], cwd=app, check=True)
    schema = (baseline / 'cohesive/published/pick-schema.sql').read_text()
    (published / 'pick-schema.sql').write_text(schema + (HERE / 'sources.sql').read_text())
    subprocess.run(['dotnet', str(published / 'Fulfillment.Application.dll'), '--describe', str(output)], check=True)


if __name__ == '__main__':
    build(*(Path(arg).resolve() for arg in sys.argv[1:]))

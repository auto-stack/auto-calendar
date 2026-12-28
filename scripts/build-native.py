"""Calendar native renderer compatibility for Auto's merged Rust generator."""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]


def adapt(src, version):
    # Nested getters in view bindings are already calls.
    src = re.sub(r'self\.(mini_month_title|mini_cells|due_banner|sel_almanac)\(\)\(\)', r'self.\1()', src)
    src = src.replace('self.mini_weekdays.clone()', 'self.mini_weekdays().clone()')
    src = re.sub(r'self\.(visible_(?:day|agenda)_events)\.len', r'self.\1().len', src)
    src = src.replace('r != 0 && r < 0 != (b < 0)', 'r != 0 && (r < 0) != (b < 0)')

    # The functions below return records, or lists of records, not scalar text.
    src = src.replace('fn visible_agenda_events(&self) -> String', 'fn visible_agenda_events(&self) -> Vec<serde_json::Value>')
    src = re.sub(r'fn (selected_almanac|build_due_banner|almanac_of|due_banner|sel_almanac)(\([^\n]*?\)) -> String', r'fn \1\2 -> serde_json::Value', src)

    def field(m):
        key = m[2]
        value = f'{m[1]}["{key}"]'
        if key in ('is_today', 'has_due', 'ok', 'is_huangdao'):
            return value + '.as_bool().unwrap_or(false)'
        if key in ('count', 'start_ymd'):
            return '(' + value + '.as_i64().unwrap_or_default() as i32)'
        return value + '.as_str().unwrap_or_default().to_owned()'

    src = re.sub(r'(self\.(?:due_banner|sel_almanac)\(\))\.(\w+)', field, src)
    src = re.sub(r'\(ev\["(tz_id|layer_id)"\]\.as_i64\(\)\.unwrap_or\(0\) as i32\)', r'ev["\1"].as_str().unwrap_or_default()', src)
    src = src.replace('norm.split(",".to_string())', '::a2r_std::str::str_split(&norm, ",")')
    src = src.replace(r'__at_idx(&(parts), (1) as i64).split("\"".to_string())', r'::a2r_std::str::str_split(&__at_idx(&(parts), 1), "\"")')
    src = src.replace('let mut lbl = raw;', 'let mut lbl = raw.clone();')
    src = re.sub(r'(self\.visible_agenda_events\(\).iter\(\).map\(\|ev\| \{ .+? \}\)\.collect)', lambda m: re.sub(r'\b(ev)\.(\w+)', field, m[1]), src)
    for name in ['num', 'len', 'str', 'trim']:
        src = re.sub(r'fn __at_' + name + r'\(v: &serde_json::Value\)([^\n]*\{)', r'fn __at_' + name + r'<T: serde::Serialize>(input: &T)\1' + '\n    let v = serde_json::to_value(input).unwrap_or_default();', src)
    # The native generator displays JSON weekday strings with quotes and joins
    # the two text nodes in each one-line category button with a line break.
    src = src.replace('format!("{}", wd)', 'wd.as_str().unwrap_or_default().to_owned()')
    src = src.replace(r'format!("{}\n{}", "●".to_string()', 'format!("{}  {}", "●".to_string()')
    src = src.replace('w-full min-h-screen bg-muted/30 text-foreground',
                      'w-full min-h-screen bg-background text-foreground')
    src = src.replace('border-primary bg-primary/5 rounded-lg items-stretch',
                      'border-primary bg-accent rounded-lg items-stretch')
    src = src.replace('self.store.wi_error.clone()',
                      'if self.store.wi_error.contains("WORK_ITEMS_FP_CRED") { '
                      '"请先连接 AutoTodo 行动项服务".to_owned() } else { self.store.wi_error.clone() }')
    main = 'fn main() -> auto_ui_runtime::ui::AppResult<()> {'
    if src.count(main) != 1 or 'api_impl::events_list(&from_date, &to_date)' not in src:
        raise RuntimeError('Calendar native UI with the in-process event repository is required')
    src = src.replace(main, main + """
    if std::env::args().any(|a| a == "--version") {
        println!("AutoCalendar @VERSION@");
        return Ok(());
    }""")
    src = src.replace('    install_generated_ui_host();', """
    install_generated_ui_host();
    if std::env::args().any(|a| a == "--self-check") {
        return calendar_self_check();
    }""")
    src += '\n' + Path(__file__).with_name('native-smoke.rs').read_text(encoding='utf-8-sig')
    return '#![cfg_attr(windows, windows_subsystem = "windows")]\n' + src.replace("@VERSION@", version)


def windows_resource(build, root, version):
    """Use the official calendar asset for the Windows icon and Explorer properties."""
    from PIL import Image

    ico = build / 'calendar.ico'
    with Image.open(root / 'assets/light/calendar-light.png') as asset:
        asset.save(ico, format='ICO', sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    numbers = version.replace('.', ',') + ',0'
    resource = build / 'calendar.rc'
    resource.write_text(f'''1 ICON "calendar.ico"
1 VERSIONINFO
FILEVERSION {numbers}
PRODUCTVERSION {numbers}
FILETYPE 1
BEGIN
 BLOCK "StringFileInfo"
 BEGIN
  BLOCK "040904B0"
  BEGIN
   VALUE "FileDescription", "AutoCalendar"
   VALUE "FileVersion", "{version}"
   VALUE "ProductName", "AutoCalendar"
   VALUE "ProductVersion", "{version}"
   VALUE "OriginalFilename", "auto-calendar.exe"
  END
 END
 BLOCK "VarFileInfo"
 BEGIN
  VALUE "Translation", 0x409, 1200
 END
END
''', encoding='ascii')
    rc = shutil.which("rc") or sorted(
        (Path(os.environ['ProgramFiles(x86)']) / "Windows Kits/10/bin").glob("*/x64/rc.exe")
    )[-1]
    subprocess.run([rc, '/nologo', resource.name], check=True, cwd=build)
    return build / 'calendar.res'


def compile_cached(cache, source, exe, link_args):
    # Allow a release machine to point at a *specific* prebuilt native SDK.
    # Rust verifies the rlib dependencies and compiler compatibility at link time.
    sdk = json.loads(cache.read_text(encoding='utf-8-sig'))
    release = Path(sdk['release']).resolve()
    deps = release / 'deps'
    command = ['rustc', '--edition=2021', '--crate-name=auto_calendar', '-Awarnings',
               '-Copt-level=s', '-Cstrip=symbols', '-Ccodegen-units=3', f'-Ldependency={deps}']
    for crate in ['auto_ui_runtime', 'auto_host_runtime', 'a2r_std', 'serde', 'serde_json']:
        lib = deps / sdk['rlibs'][crate]
        if not lib.is_file():
            raise FileNotFoundError(lib)
        command += ['--extern', f'{crate}={lib}']
    paths = {lib.parent for lib in release.glob('build/*/out/*.lib')}
    registry = Path(os.environ.get('CARGO_HOME', Path.home() / '.cargo')) / 'registry/src'
    paths.update(lib.parent for lib in registry.glob('*/windows_x86_64_msvc-*/lib/windows.*.lib'))
    command += [f'-Lnative={d}' for d in sorted(paths)]
    subprocess.run([*command, *link_args, source, '-o', exe], check=True, cwd=source.parent)


def compile_cargo(project, source, exe, link_args):
    # auto gen writes the member manifest to generated/ and a separate workspace.
    workspace = project / 'rust-workspace'
    manifest = workspace / 'Cargo.toml'
    content = manifest.read_text(encoding='utf8')
    manifest.write_text(content.replace('members = [', 'members = [ "calendar",', 1), encoding='utf8')
    member = workspace / 'calendar'
    (member / 'src').mkdir(parents=True)
    shutil.copyfile(source, member / 'src/main.rs')
    generated = (project / 'generated/Cargo.toml').read_text(encoding='utf8')
    (member / 'Cargo.toml').write_text(
        re.sub(r'(?m)^name = "calendar-[a-z0-9]+"', 'name = "auto-calendar"', generated), encoding='utf8')
    target = Path(os.environ.get('CARGO_TARGET_DIR', project.parent / 'target')).resolve()
    subprocess.run(['cargo', 'rustc', '--release', '-j', '3', '--target-dir', target,
                    '--bin', 'auto-calendar', '--', *link_args], check=True, cwd=member)
    shutil.copy2(target / 'release' / exe.name, exe)


def generate(root, build, args):
    project = Path(tempfile.mkdtemp(dir=build, prefix='calendar-'))
    for name in ('src', 'vendor'):
        shutil.copytree(REPO / name, project / name)
    pac = (REPO / 'pac.at').read_text(encoding='utf8')
    (project / 'pac.at').write_text(
        pac.replace('../auto-todo/', (root / 'auto-todo').as_posix() + '/'), encoding='utf8')
    env = os.environ.copy()
    env.update(AUTO_LANG_ROOT=str(root / 'auto-lang'), AUTO_UI_ROOT=str(root / 'auto-ui'),
               AUTO_WEB_ROOT=str(root / 'auto-web'), AUTO_VM_MERGE='0',
               CARGO_MANIFEST_DIR=str(root / 'auto-lang/crates/auto-lang'),
               RUST_MIN_STACK='33554432', CARGO_BUILD_JOBS='3')
    if args.auto_ui_tool:
        env['AUTO_UI_TOOL_BIN'] = str(args.auto_ui_tool.resolve())
    subprocess.run([args.auto, 'gen', '-r', 'rust', '-o', 'generated'], cwd=project, env=env, check=True)
    return project


def main():
    parser = argparse.ArgumentParser(description="Build the native AutoCalendar release.")
    parser.add_argument('--autostack-root', type=Path, default=os.environ.get('AUTOSTACK_ROOT'))
    parser.add_argument('--output-dir', type=Path, default=REPO / 'target/native')
    parser.add_argument('--auto', default=os.environ.get('AUTO_BIN', 'auto'))
    parser.add_argument('--auto-ui-tool', type=Path)
    parser.add_argument('--windows-sdk-cache', type=Path, help="prebuilt Windows Rust SDK manifest")
    args = parser.parse_args()
    root = (args.autostack_root or next(p for p in REPO.parents if (p / 'auto-lang').is_dir())).resolve()
    build = args.output_dir.resolve()
    build.mkdir(parents=True, exist_ok=True)
    version = re.search(r'(?m)^version: "(\d+\.\d+\.\d+)"', (REPO / 'pac.at').read_text(encoding='utf8'))[1]
    project = generate(root, build, args)
    source = project / 'native.rs'
    src = (project / 'generated/src/main.rs').read_text(encoding='utf8')
    source.write_text(adapt(src, version), encoding='utf8')
    win = sys.platform == 'win32'
    exe = project / ('auto-calendar.exe' if win else 'auto-calendar')
    link_args = []
    if win:
        resource = windows_resource(project, root, version)
        link_args = ['-Clink-arg=/STACK:268435456', f'-Clink-arg={resource}']
    if win and args.windows_sdk_cache:
        compile_cached(args.windows_sdk_cache, source, exe, link_args)
    else:
        compile_cargo(project, source, exe, link_args)
    check = subprocess.run([exe, '--self-check'], capture_output=True, text=True,
                           encoding='utf8', cwd=project, timeout=10)
    if check.returncode != 0 or not check.stdout.startswith('PASS AutoCalendar native UI'):
        raise RuntimeError(f'Calendar self-check failed: {check.stderr}')
    print(check.stdout.strip())
    shutil.copy2(exe, build / exe.name)
    print(build / exe.name)


if __name__ == "__main__":
    main()

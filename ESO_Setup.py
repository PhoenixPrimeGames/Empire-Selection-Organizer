"""Empire Selection Organizer: installation, updates and collection maintenance."""
import ctypes
import csv
import stat
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
import threading
import queue
from tkinter import ttk, messagebox, filedialog

FILES = ('tools/ESO_Organizer.exe', 'tools/ESO_Launcher.exe',
         'eso_resources/eso_separator_template.txt')


def empire_path():
    """Resolve the Windows Documents folder, including redirection."""
    if os.name != 'nt':
        raise OSError('Windows is required.')
    buf = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) != 0:
        raise OSError('Cannot locate Documents.')
    return Path(buf.value) / 'Paradox Interactive/Stellaris/user_empire_designs_v3.4.txt'


def package_root():
    """Locate the package root (setup script or executable sits at root)."""
    return Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent


def install_root():
    """Use a per-user installation location."""
    return Path(os.environ['LOCALAPPDATA']) / 'EmpireSelectionOrganizer'


def launch_option(root):
    """Return the Steam wrapper command with its quoted absolute path."""
    return f'"{root / FILES[1]}" %command%'


def validate_package(source):
    """Check the required payload before creating an installation."""
    for name in FILES:
        p = source / name
        if not p.is_file() or p.stat().st_size == 0:
            raise ValueError(f'Missing or empty package file: {p}')


def install(source, destination):
    """Stage a fresh installation, verifying copies before publishing."""
    validate_package(source)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('An installation already exists. Use Update / repair.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='ESO-setup-', dir=destination.parent))
    try:
        for name in FILES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, target)
            if target.read_bytes() != (source / name).read_bytes():
                raise OSError(f'Copy verification failed: {name}')
        (stage / 'installation.json').write_text(json.dumps({'version': '1.0.0', 'files': list(FILES)}, indent=2), encoding='utf-8')
        if destination.exists() or destination.is_symlink():
            raise FileExistsError('Destination appeared during installation.')
        # Windows rename refuses to overwrite an existing destination.
        stage.rename(destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def ensure_idle():
    """Refuse lifecycle changes while game or ESO executables are running."""
    if os.name != 'nt':
        raise OSError('Windows is required.')
    tasklist = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
    result = subprocess.run([str(tasklist), '/FO', 'CSV', '/NH'],
                            capture_output=True, text=True, errors='replace',
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                            check=True)
    rows = list(csv.reader(result.stdout.splitlines()))
    if not rows or not any(len(row) >= 5 for row in rows):
        raise OSError('Unable to verify running processes.')
    blocked = {'stellaris.exe', 'dowser.exe', 'eso_launcher.exe', 'eso_organizer.exe', 'paradox launcher.exe'}
    found = blocked.intersection(row[0].lower() for row in rows if row)
    if found:
        raise ValueError('Close Stellaris, its launcher and ESO tools first: ' + ', '.join(sorted(found)))


def verify_owned_tree(destination):
    """Accept only a recognized installation containing known paths; reject links."""
    allowed = set(FILES) | {'installation.json', 'tools', 'eso_resources'}
    def check_link(path):
        info = path.lstat()
        if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError(f'Links or reparse points are not supported: {path}')
    check_link(destination)
    if not destination.is_dir():
        raise ValueError('Installation directory is invalid.')
    for item in destination.rglob('*'):
        check_link(item)
        name = item.relative_to(destination).as_posix()
        if name not in allowed or (item.is_dir() != (name in {'tools', 'eso_resources'})):
            raise ValueError(f'Unexpected installation item; no files changed: {item}')
    manifest = json.loads((destination / 'installation.json').read_text(encoding='utf-8'))
    # Accept legacy manifests so existing installations can be updated or removed.
    recognized = manifest.get('version') == '1.0.0' or manifest.get('stage') in {'15A-B1', '15A-B3'}
    if not recognized or manifest.get('files') != list(FILES):
        raise ValueError('Unrecognized installation manifest.')


def quarantine(destination):
    """Move the known installation into a unique sibling recovery directory."""
    holder = Path(tempfile.mkdtemp(prefix='ESO-recovery-', dir=destination.parent))
    old = holder / 'installation'
    try:
        destination.rename(old)
    except BaseException:
        holder.rmdir()
        raise
    return holder, old


def update_installation(source, destination):
    """Stage verified new files, preserve old installation until publication succeeds."""
    if source.resolve().is_relative_to(destination.resolve()):
        raise ValueError('Run setup from an external package, not the installed directory.')
    verify_owned_tree(destination)
    ensure_idle()
    holder = Path(tempfile.mkdtemp(prefix='ESO-update-', dir=destination.parent))
    new = holder / 'new'
    try:
        install(source, new)
        verify_owned_tree(destination)
        ensure_idle()
        recovery, old = quarantine(destination)
        try:
            new.rename(destination)
        except BaseException:
            try:
                old.rename(destination)
                recovery.rmdir()
            except OSError as exc:
                raise OSError(f'Update rollback failed. Original installation retained at {old}: {exc}') from exc
            raise
        # Keep recovery files rather than risking deletion after a successful swap.
        return recovery
    finally:
        if holder.exists():
            shutil.rmtree(holder)


def uninstall_installation(destination, empire):
    """Remove separators first, then detach the recognized installation."""
    if package_root().resolve().is_relative_to(destination.resolve()):
        raise ValueError('Run setup from an external package.')
    verify_owned_tree(destination)
    ensure_idle()
    command = maintenance_command(destination, empire, 'remove-separators')
    code, output = run_maintenance(command)
    if code != 0:
        raise OSError(f'Separator removal failed (exit {code}). Installation retained.\n{output}')
    verify_owned_tree(destination)
    ensure_idle()
    recovery, old = quarantine(destination)
    # Delete only known files; never recursively delete the installed tree.
    try:
        for name in (*FILES, 'installation.json'):
            (old / name).unlink(missing_ok=True)
        for name in ('tools', 'eso_resources'):
            if (old / name).exists():
                (old / name).rmdir()
        old.rmdir()
        recovery.rmdir()
        return output, None
    except OSError:
        return output, recovery


def maintenance_command(destination, empire, action, backup=None):
    """Build a fixed argument vector for the installed organizer."""
    exe = destination / FILES[0]
    if not exe.is_file():
        raise FileNotFoundError(f'Organizer not found: {exe}')
    if not empire.is_file():
        raise FileNotFoundError(f'Empire file not found: {empire}')
    command = [str(exe), str(empire)]
    if action == 'restore':
        if backup is None or not backup.is_file():
            raise ValueError('Select an existing backup file.')
        if backup.resolve() == empire.resolve():
            raise ValueError('The active empire file is not a backup.')
        command.extend(['--restore', str(backup)])
    elif action in ('apply', 'remove-separators'):
        command.append('--' + action)
    elif action != 'analyze':
        raise ValueError('Unknown maintenance operation.')
    return command


def run_maintenance(command):
    """Capture the organizer output and return its actual exit code."""
    result = subprocess.run(command, cwd=str(Path(command[0]).parent),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors='replace',
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                            check=False)
    return result.returncode, result.stdout


def main():
    """Present installation status and a copyable Steam launch option."""
    root = tk.Tk()
    root.withdraw()
    root.title('Empire Selection Organizer | Setup v1.0.0')

    # Keep the entire interface accessible even on a small display.
    viewport = ttk.Frame(root)
    viewport.pack(fill='both', expand=True)
    viewport.rowconfigure(0, weight=1)
    viewport.columnconfigure(0, weight=1)
    canvas = tk.Canvas(viewport, highlightthickness=0, borderwidth=0,
                       background=ttk.Style(root).lookup('TFrame', 'background') or '#f0f0f0')
    vertical = ttk.Scrollbar(viewport, orient='vertical', command=canvas.yview)
    horizontal = ttk.Scrollbar(viewport, orient='horizontal', command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    canvas.grid(row=0, column=0, sticky='nsew')
    vertical.grid(row=0, column=1, sticky='ns')
    horizontal.grid(row=1, column=0, sticky='ew')
    frame = ttk.Frame(canvas, padding=20)
    content = canvas.create_window(0, 0, window=frame, anchor='nw')

    def fit_content(event=None):
        # Requested size includes the controls; extra space expands the output.
        width = max(canvas.winfo_width(), frame.winfo_reqwidth())
        height = max(canvas.winfo_height(), frame.winfo_reqheight())
        if int(float(canvas.itemcget(content, 'width'))) != width or int(float(canvas.itemcget(content, 'height'))) != height:
            canvas.itemconfigure(content, width=width, height=height)
        canvas.configure(scrollregion=(0, 0, width, height))

    canvas.bind('<Configure>', fit_content)
    frame.bind('<Configure>', fit_content)

    ttk.Label(frame, text='Empire Selection Organizer', font=('Segoe UI', 18, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='Installation, launch configuration and maintenance').pack(anchor='w', pady=(0, 15))
    status = tk.StringVar()
    option = tk.StringVar()
    detail = tk.StringVar()
    ttk.Label(frame, textvariable=status, justify='left', wraplength=650).pack(anchor='w')
    ttk.Label(frame, text='Steam launch options:', padding=(0, 15, 0, 4)).pack(anchor='w')
    ttk.Entry(frame, textvariable=option, state='readonly').pack(fill='x')
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=12)
    ttk.Label(frame, textvariable=detail, wraplength=650, justify='left').pack(anchor='w')

    maintenance = ttk.LabelFrame(frame, text='Empire maintenance', padding=8)
    maintenance.pack(fill='x', pady=(12, 8))
    output_frame = ttk.LabelFrame(frame, text='Operation output', padding=6)
    output_frame.pack(fill='both', expand=True)
    output = tk.Text(output_frame, height=12, wrap='word', state='disabled')
    scroll = ttk.Scrollbar(output_frame, command=output.yview)
    output.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right', fill='y')
    output.pack(side='left', fill='both', expand=True)
    busy = False
    results = queue.Queue()
    maintenance_buttons = []

    def show_output(text):
        output.configure(state='normal')
        output.delete('1.0', 'end')
        output.insert('end', text)
        output.configure(state='disabled')

    def refresh():
        """Report real filesystem state; never modify empire files."""
        try:
            dest = install_root()
            installed = all((dest / f).is_file() for f in FILES) and (dest / 'installation.json').is_file()
            empire = empire_path()
            package_ok = True
            try:
                validate_package(package_root())
            except (OSError, ValueError):
                package_ok = False
            status.set(f'Package: {"Ready" if package_ok else "Missing required files"}\nEmpire file: {"Detected" if empire.is_file() else "Not found"}\nInstallation: {"Present" if installed else "Incomplete or absent"}\nDestination: {dest}')
            option.set(launch_option(dest) if installed else '')
            install_button.configure(state='normal' if package_ok and empire.is_file() and not dest.exists() else 'disabled')
            copy_button.configure(state='normal' if installed else 'disabled')
            for button in maintenance_buttons:
                button.configure(state='normal' if installed and empire.is_file() and not busy else 'disabled')
            update_button.configure(state='normal' if package_ok and dest.exists() and not busy else 'disabled')
            uninstall_button.configure(state='normal' if installed and empire.is_file() and not busy else 'disabled')
            if busy:
                install_button.configure(state='disabled')
        except (OSError, ValueError, KeyError) as exc:
            status.set(str(exc))
            install_button.configure(state='disabled')
            copy_button.configure(state='disabled')
            update_button.configure(state='disabled')
            uninstall_button.configure(state='disabled')
            for button in maintenance_buttons:
                button.configure(state='disabled')

    def do_install():
        """Install only after explicit user confirmation."""
        try:
            dest = install_root()
            if not messagebox.askyesno('Install ESO', f'Install automation files to {dest}?'):
                return
            if not empire_path().is_file():
                raise FileNotFoundError('Empire design file not found.')
            install(package_root(), dest)
            detail.set('Installed. Copy the launch option into Steam manually. Keep Controlled Folder Access enabled; authorize the new organizer path if required.')
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('Installation failed', str(exc))
        finally:
            refresh()

    def do_update():
        if busy:
            return
        if not messagebox.askyesno('Update or repair ESO', 'Close Stellaris and its launcher. Replace the installed utility with the files from this package? The old utility will be retained in a recovery directory.', parent=root):
            return
        try:
            recovery = update_installation(package_root(), install_root())
            detail.set(f'Update/repair complete. Previous utility retained at {recovery}. Check Defender authorization if needed.')
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            messagebox.showerror('Update failed', str(exc), parent=root)
        finally:
            refresh()

    def do_uninstall():
        if busy:
            return
        if not messagebox.askyesno('Uninstall ESO', 'First remove the ESO wrapper from Steam launch options, preserving any other options. Close Stellaris and its launcher. Have you completed these steps?', parent=root):
            return
        if not messagebox.askyesno('Confirm removal', 'Remove category separators and installed automation files? Empire backups will be retained. Disable or unsubscribe from the mod separately.', parent=root):
            return
        try:
            text, recovery = uninstall_installation(install_root(), empire_path())
            show_output(text)
            detail.set('Uninstalled. Disable the Stellaris mod separately.' if recovery is None else f'Installation detached; some utility files remain at {recovery}. Disable the mod separately.')
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            show_output(str(exc))
            messagebox.showerror('Uninstallation failed', str(exc), parent=root)
        finally:
            refresh()

    def copy_option():
        """Copy the exact generated launch option."""
        root.clipboard_clear()
        root.clipboard_append(option.get())
        detail.set('Launch option copied. Paste it into Stellaris Properties > General > Launch Options.')

    def finish_operation():
        nonlocal busy
        try:
            code, text = results.get_nowait()
        except queue.Empty:
            root.after(100, finish_operation)
            return
        busy = False
        show_output(text + f'\nExit code: {code}\n')
        detail.set('Operation completed successfully.' if code == 0 else
                   'Operation failed. Review the output. Keep security protections enabled.')
        refresh()

    def start_operation(action):
        nonlocal busy
        if busy:
            return
        try:
            empire = empire_path()
            backup = None
            if action == 'restore':
                selected = filedialog.askopenfilename(parent=root, title='Choose an ESO backup',
                    initialdir=str(empire.parent), filetypes=[('ESO backups', '*.bak'), ('All files', '*.*')])
                if not selected:
                    return
                backup = Path(selected)
            command = maintenance_command(install_root(), empire, action, backup)
            if action != 'analyze':
                explanation = {'apply': 'Organize the active empire collection?',
                    'remove-separators': 'Remove ESO separators? Steam launch integration will regenerate them on the next launch.',
                    'restore': f'Restore this backup? This replaces the active collection, including newer designs.\n{backup}'}[action]
                if not messagebox.askyesno('Confirm operation', explanation + '\n\nClose Stellaris first. The organizer will back up the current file if changes are required.', parent=root):
                    return
            busy = True
            show_output('Running organizer...\n')
            detail.set('Operation in progress.')
            refresh()
            def worker():
                try:
                    results.put(run_maintenance(command))
                except Exception as exc:
                    results.put((1, f'Unable to run organizer: {exc}'))
            threading.Thread(target=worker, daemon=True).start()
            root.after(100, finish_operation)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('Operation unavailable', str(exc), parent=root)

    def open_backups():
        try:
            os.startfile(str(empire_path().parent))
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror('Cannot open backup directory', str(exc), parent=root)

    def close_window():
        if busy:
            messagebox.showinfo('Operation in progress', 'Wait for the organizer to finish before closing setup.', parent=root)
        else:
            root.destroy()

    root.protocol('WM_DELETE_WINDOW', close_window)
    install_button = ttk.Button(buttons, text='Install ESO', command=do_install)
    install_button.pack(side='left', padx=(0, 8))
    copy_button = ttk.Button(buttons, text='Copy launch option', command=copy_option)
    copy_button.pack(side='left', padx=(0, 8))
    ttk.Button(buttons, text='Refresh', command=refresh).pack(side='left')
    lifecycle = ttk.Frame(frame)
    lifecycle.pack(fill='x', pady=(4, 4), before=maintenance)
    update_button = ttk.Button(lifecycle, text='Update / repair', command=do_update)
    update_button.pack(side='left', padx=(0, 8))
    uninstall_button = ttk.Button(lifecycle, text='Uninstall ESO', command=do_uninstall)
    uninstall_button.pack(side='left')
    for i, (label, action) in enumerate([
        ('Analyze collection', 'analyze'), ('Organize now', 'apply'),
        ('Remove separators', 'remove-separators'), ('Restore backup', 'restore'),
        ('Open backup directory', None)]):
        button = ttk.Button(maintenance, text=label,
            command=open_backups if action is None else lambda a=action: start_operation(a))
        button.grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky='ew')
        maintenance_buttons.append(button)
    for i in range(3):
        maintenance.columnconfigure(i, weight=1)
    def scroll_window(event):
        # Let the output text widget retain its native wheel scrolling.
        widget = event.widget
        if widget == output or widget == scroll:
            return
        if event.delta:
            canvas.yview_scroll(-int(event.delta / 120) or (-1 if event.delta > 0 else 1), 'units')
            return 'break'

    root.bind('<MouseWheel>', scroll_window, add='+')
    # Status text can grow after a maintenance operation. Refit on changes.
    for variable in (status, detail):
        variable.trace_add('write', lambda *_: root.after_idle(fit_content))
    refresh()
    root.update_idletasks()

    # Measure after all widgets exist and status has been populated.
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    left, top, right, bottom = 0, 0, screen_w, screen_h
    if os.name == 'nt':
        # SPI_GETWORKAREA returns the primary desktop work area, excluding taskbar.
        try:
            from ctypes import wintypes
            work = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0):
                left, top, right, bottom = work.left, work.top, work.right, work.bottom
        except (AttributeError, OSError):
            pass
    max_w = max(1, right - left - 48)
    max_h = max(1, bottom - top - 80)
    desired_w = max(760, frame.winfo_reqwidth() + vertical.winfo_reqwidth() + 8)
    desired_h = max(520, frame.winfo_reqheight() + horizontal.winfo_reqheight() + 8)
    width, height = min(desired_w, max_w), min(desired_h, max_h)
    root.minsize(min(480, width), min(360, height))
    x = left + max(0, (right - left - width) // 2)
    y = top + max(0, (bottom - top - height - 40) // 2)
    root.geometry(f'{width}x{height}{x:+d}{y:+d}')
    root.deiconify()
    root.after_idle(fit_content)
    root.mainloop()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
import argparse
import dataclasses
import grp
import json
import math
import os
import pwd
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
BUILD = PROJECT / 'build'
WINEX11 = BUILD / 'wine-runtime' / 'lib' / 'wine' / 'x86_64-unix' / 'winex11.so'
OLD_ABOVE_FULLSCREEN = BUILD / 'above-fullscreen'
BRIDGE = PROJECT / 'bridge' / 'tappo-bridge.py'
TAPPO_LAUNCH = PROJECT / 'runtime' / 'tappo-launch'
TAPPO_QUIT = PROJECT / 'runtime' / 'tappo-quit'
WINDOW = PROJECT / 'settings' / 'settings.qml'
RAISE_SCRIPT = PROJECT / 'settings' / 'raise-window.js'
RAISE_SCRIPT_NAME = 'wuwa-tappo-settings-raise'
REPORT = PROJECT / 'report.py'
RUNTIME_STAMP = BUILD / 'wine-runtime' / '.patched'
RUNTIME_WINE = BUILD / 'wine-runtime' / 'bin' / 'wine'
HOME = Path.home()
TAPPO_ICON = HOME / '.local' / 'share' / 'icons' / 'hicolor' / '256x256' / 'apps' / 'wuwa-tappo.png'
TAPPO_UNITS = 'app-wuwa*tappo@*'
STATUS_SECONDS = 3
LOG_LINES = 80
SETTINGS_FILE = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config') / 'wuwa-tappo' / 'settings.conf'
APPLICATIONS = HOME / '.local' / 'share' / 'applications'
MENU_ENTRY = APPLICATIONS / 'wuwa-tappo.desktop'
SETTINGS_ENTRY = APPLICATIONS / 'wuwa-tappo-settings.desktop'
AUTOSTART_ENTRY = HOME / '.config' / 'autostart' / 'wuwa-tappo.desktop'
DEFAULT_PREFIX = HOME / 'Games' / 'wuwa-tappo'
UNIT = 'tappo-bridge.service'
TAPPO_PROCESS = r'\\WuwaTappo\.exe( |$)'
APP_CLASS = 'wuwatappo.exe'
WINDOW_MARKER = 'tappo-settings:'
TRUE_WORDS = ('yes', 'true', 'on', '1')
FALSE_WORDS = ('no', 'false', 'off', '0')
BLUR_EFFECTS = (
	('better_blur_dx', 'Effect-better-blur-dx'), ('forceblur', 'Effect-blurplus'), ('forceblur_x11', 'Effect-blurplus'),
)
# kglobalaccel treats a component named after a desktop file as that app, and _launch as starting it, which is what System Settings' Add Application does.
SETTINGS_SHORTCUT = ('wuwa-tappo-settings.desktop', '_launch', 'Wuwa Tappo Settings', 'Wuwa Tappo Settings')
QT_MODIFIERS = (('Meta', 0x10000000), ('Ctrl', 0x04000000), ('Alt', 0x08000000), ('Shift', 0x02000000))
QT_KEY_MASK = 0x01ffffff
QT_KEY_NAMES = {
	0x20: 'Space', 0x01000000: 'Esc', 0x01000001: 'Tab', 0x01000003: 'Backspace', 0x01000004: 'Return', 0x01000005: 'Enter',
	0x01000006: 'Ins', 0x01000007: 'Del', 0x01000008: 'Pause', 0x01000009: 'Print', 0x01000010: 'Home', 0x01000011: 'End',
	0x01000012: 'Left', 0x01000013: 'Up', 0x01000014: 'Right', 0x01000015: 'Down', 0x01000016: 'PgUp', 0x01000017: 'PgDown',
	0x01000026: 'ScrollLock', 0x01000055: 'Menu',
	**{0x01000030 + number: f'F{number + 1}' for number in range(35)},
	**{code: chr(code) for code in range(0x21, 0x7f) if not chr(code).islower()},
}
MODIFIER_NAMES = {'meta': 'Meta', 'super': 'Meta', 'win': 'Meta', 'ctrl': 'Ctrl', 'control': 'Ctrl', 'alt': 'Alt', 'shift': 'Shift'}
KEY_ALIASES = {'escape': 'Esc', 'insert': 'Ins', 'delete': 'Del', 'pageup': 'PgUp', 'pagedown': 'PgDown'}

HEADER = (
	'# Wuwa Tappo\'s settings on Linux, as tappo-settings writes them.\n'
	'# Only what differs from the defaults is kept, and tappo-settings show lists every setting with where its value comes from.\n'
	'# A flag in the bridge\'s unit, or the matching variable in the launcher\'s environment, wins over this file.\n'
)

GROUPS = (
	('integration', 'Desktop integration'),
	('fullscreen', 'Fullscreen and game mode'),
	('input', 'Input'),
	('cursor', 'Cursor'),
	('copy', 'Taskbar copy'),
	('screens', 'Screens'),
	('updates', 'Updates'),
	('launch', 'Launch'),
	('advanced', 'Advanced'),
)
GROUP_IDS = [group for group, _ in GROUPS]

TAGS = {
	'integration': '',
	'bridge': 'restarts the bridge',
	'launch': 'next time Tappo starts',
	'quit': 'next time Tappo quits',
}

SOURCES = {
	'default': '',
	'file': 'from the settings file',
	'unit': 'from the bridge\'s unit',
	'environment': 'from the environment',
	'desktop': '',
}

PINNED_BY_UNIT = 'Set by a flag in the bridge\'s unit, which wins over this (systemctl --user edit tappo-bridge to change it).'


@dataclasses.dataclass
class Setting:
	key: str
	group: str
	label: str
	kind: str
	default: object
	help: str
	applies: str
	choices: tuple = ()
	flag: str = ''
	inverted: bool = False
	variable: str = ''
	unit: str = ''
	requires: tuple = ()


INTEGRATION_SETTINGS = (
	Setting(
		'menu-entry', 'integration', 'Wuwa Tappo in the app menu', 'bool', True,
		'Off only hides it, since the browser login comes back through it.', 'integration',
	),
	Setting(
		'settings-entry', 'integration', 'Wuwa Tappo Settings in the app menu', 'bool', True,
		'This window. tappo-settings in a terminal opens it too.', 'integration',
	),
	Setting(
		'settings-shortcut', 'integration', 'Shortcut that opens this window', 'shortcut', '',
		'A global shortcut, which System Settings lists under Shortcuts with the rest once it\'s set.', 'integration',
	),
	Setting(
		'autostart', 'integration', 'Start Tappo when you log in', 'bool', False,
		'An entry in ~/.config/autostart, which the Autostart page in System Settings lists too.', 'integration',
	),
	Setting(
		'desktop-shortcut', 'integration', 'Shortcut on the desktop', 'bool', True,
		'A wuwa-tappo.desktop on your desktop that starts Tappo with all the fixes.', 'integration',
	),
	Setting(
		'corners-exclusion', 'integration', 'Leave Tappo out of Rounded Corners', 'bool', True,
		'Rounded Corners draws an outline round Tappo\'s panels.', 'integration',
	),
	Setting(
		'blur-exclusion', 'integration', 'Leave Tappo out of Better Blur', 'bool', True,
		'Better Blur is set to blur every window it isn\'t told to skip, and Tappo\'s windows cover the whole screen, '
		'so without this everything behind them gets blurred.', 'integration',
	),
)

LAUNCH_SETTINGS = (
	Setting(
		'above-fullscreen', 'fullscreen', 'Keep the pet above fullscreen games', 'bool', True,
		'On, the pet stays over fullscreen games as it does on Windows, and Show Taskbar Icon lists the bridge\'s copy of it. '
		'Off, fullscreen games cover it again, clicks on that spot included, and the taskbar lists Tappo itself.', 'launch',
	),
	Setting(
		'huge-pages', 'launch', 'Transparent huge pages for Tappo', 'bool', False,
		'With transparent huge pages set to always, the kernel hands out a whole 2 MB the first time Chromium touches any part '
		'of a 2 MB stretch, which cost Tappo about 180 MB, so the launcher turns them off for Tappo only. '
		'TAPPO_HUGE_PAGES in the environment wins over this.', 'launch', variable='TAPPO_HUGE_PAGES',
	),
	Setting(
		'explicit-sync', 'launch', 'NVIDIA explicit sync', 'bool', False,
		'Only matters on NVIDIA. With it on, Xwayland only takes a frame once it has finished rendering, but Wine copies '
		'WebView2\'s frames straight away, so Tappo\'s panels always show the frame before. '
		'__NV_X11_DISABLE_EXPLICIT_SYNC in the environment wins over this.', 'launch', variable='__NV_X11_DISABLE_EXPLICIT_SYNC',
	),
	Setting(
		'malloc-arenas', 'launch', 'malloc arenas per process', 'integer', 2,
		'How many arenas glibc keeps in each of Tappo\'s processes. NVIDIA\'s driver mallocs from many threads in WebView2\'s '
		'GPU process, and with two, the first time the panel opened cost about 270 MB instead of 400 MB. '
		'0 leaves it to glibc, and GLIBC_TUNABLES in the environment wins over this.', 'launch', variable='GLIBC_TUNABLES',
	),
	Setting(
		'wine-debug', 'launch', 'Wine debug channels', 'text', 'fixme-dxgi',
		'What Wine logs, the way WINEDEBUG takes it. fixme-dxgi drops the fixme WebView2 prints on every frame, '
		'3 million lines in an evening; fixme-all drops Tappo\'s other fixmes too, still about 1,800 lines every 10 minutes. '
		'Leave err on, as report.py looks for some of those lines. Empty gives Wine\'s own default, '
		'and WINEDEBUG in the environment wins over this.', 'launch', variable='WINEDEBUG',
	),
	Setting(
		'quit-timeout', 'launch', 'Time Tappo gets to quit', 'number', 15.0,
		'Seconds Tappo gets to close properly when you log out or it\'s restarted from here, before it\'s killed. '
		'TAPPO_QUIT_TIMEOUT in the environment wins over this.', 'quit', variable='TAPPO_QUIT_TIMEOUT', unit='s',
	),
)

# The bridge's argparse options are the only definition of its settings, so only where each goes and what it's called lives here.
# A new option lands in Advanced, under its own name, until it gets a line.
BRIDGE_PLACES = {
	'menu-item': ('integration', 'Linux Settings in Tappo\'s own menus', ''),
	'menu-item-label': ('integration', 'What that item says', ''),
	'fullscreen-poll': ('fullscreen', 'Check for a fullscreen app in front every', 's'),
	'front-script': ('fullscreen', 'Ask KWin which window is in front', ''),
	'keep-take-focus': ('fullscreen', 'Let a click on the pet take the keyboard', ''),
	'mouse-hand': ('input', 'Stand-in a mouse click sends', ''),
	'real-keys': ('input', 'Send your real keys instead of stand-ins', ''),
	'shortcuts': ('input', 'Tappo\'s shortcuts work from any app', ''),
	'menu-close': ('input', 'Close Tappo\'s menu on a click anywhere else', ''),
	'ignore': ('input', 'Skip input devices whose name contains', ''),
	'hardware-input': ('input', 'Send through Wine\'s hardware input call', ''),
	'direct-wait': ('input', 'Wait for Xwayland to report a press for', 's'),
	'cursor-poll': ('cursor', 'Check for the pointer leaving X windows every', 's'),
	'cursor-margin': ('cursor', 'Keep the moved cursor this far from X windows', 'px'),
	'cursor-recheck': ('cursor', 'Look for windows over the moved cursor every', 's'),
	'mirror-poll': ('copy', 'Look again for the taskbar copy every', 's'),
	'mirror-settle': ('copy', 'Keep a new copy invisible for', 's'),
	'pin-script': ('copy', 'Ask KWin when a fullscreen window covers the copy', ''),
	'screen-poll': ('screens', 'Check which screen the pet is on every', 's'),
	'screen-settle': ('screens', 'Let the screens settle for', 's'),
	'screen-switch-wait': ('screens', 'Give each screen switch', 's'),
	'screen-file': ('screens', 'Remember the pet\'s screen in', ''),
	'update-notice': ('updates', 'Tell me when an update is waiting', ''),
	'update-notice-delay': ('updates', 'Wait before telling me for', 's'),
	'keep-drop-targets': ('advanced', 'Leave Tappo\'s windows as drop targets', ''),
	'poll': ('advanced', 'Check for Tappo every', 's'),
	'grace': ('advanced', 'Keep the bridge going after Tappo closes for', 's'),
	'verbose': ('advanced', 'Log every key the helper sends', ''),
}

GROUP_REQUIREMENTS = {
	'copy': (
		'above-fullscreen', True,
		'Only used while the pet stays above fullscreen games, since otherwise the window manager lists Tappo itself.',
	),
}
KEY_REQUIREMENTS = {
	'menu-item-label': ('menu-item', True, 'Only used while the item is in Tappo\'s menus.'),
	'keep-take-focus': (
		'above-fullscreen', False,
		'Only matters while fullscreen games can cover the pet, as the window manager then handles its click layer.',
	),
}

KEY_ORDER = [setting.key for setting in (*INTEGRATION_SETTINGS, *LAUNCH_SETTINGS)] + list(BRIDGE_PLACES)
# The item in Tappo's menus is another way into this window, so it follows the shortcut instead of ending the page.
KEY_ORDER[KEY_ORDER.index('settings-shortcut') + 1:KEY_ORDER.index('settings-shortcut') + 1] = ('menu-item', 'menu-item-label')


def warn(message):
	print(f'tappo-settings: {message}', file=sys.stderr)


def run_quietly(*command, timeout=10):
	try:
		result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
	except (OSError, subprocess.TimeoutExpired):
		return None
	return result.stdout if result.returncode == 0 else None


def boolean(raw):
	word = str(raw).strip().lower()
	if word in TRUE_WORDS:
		return True
	if word in FALSE_WORDS:
		return False
	raise ValueError(f'{raw!r} isn\'t yes or no')


def text_list(raw):
	return [part.strip() for part in raw.split(',') if part.strip()]


def shortcut_code(text):
	text = text.strip()
	# The plus key itself, as in Ctrl++, leaves an empty name behind when split.
	if text == '+' or text.endswith('++'):
		parts = [*filter(None, text[:-1].split('+')), '+']
	else:
		parts = text.split('+')
	code = 0
	for part in parts[:-1]:
		modifier = MODIFIER_NAMES.get(part.strip().lower())
		if not modifier:
			raise ValueError(f'has {part.strip()!r} where Meta, Ctrl, Alt or Shift would go')
		code |= dict(QT_MODIFIERS)[modifier]
	key = parts[-1].strip()
	key = KEY_ALIASES.get(key.lower(), key)
	codes = {name.lower(): number for number, name in QT_KEY_NAMES.items()}
	if key.lower() not in codes:
		raise ValueError(f'ends in {key!r}, which isn\'t a key tappo-settings knows')
	return code | codes[key.lower()]


def shortcut_text(code):
	name = QT_KEY_NAMES.get(code & QT_KEY_MASK)
	if not name:
		return None
	return '+'.join([*(modifier for modifier, bit in QT_MODIFIERS if code & bit), name])


def parse_value(setting, raw):
	raw = raw.strip()
	if setting.kind == 'bool':
		return boolean(raw)
	if setting.kind == 'shortcut':
		return '' if raw.lower() in ('', 'none') else shortcut_text(shortcut_code(raw))
	if setting.kind == 'list':
		return text_list(raw)
	if setting.kind == 'choice':
		if raw not in setting.choices:
			raise ValueError(f'has to be one of {", ".join(setting.choices)}')
		return raw
	if setting.kind in ('number', 'integer'):
		value = (float if setting.kind == 'number' else int)(raw)
		if value < 0 or not math.isfinite(value):
			raise ValueError('has to be 0 or more')
		return value
	return raw


def format_value(setting, value):
	if setting.kind == 'bool':
		return 'yes' if value else 'no'
	if setting.kind == 'list':
		return ', '.join(value)
	if setting.kind == 'number':
		return f'{value:g}'
	return str(value)


def sentence(text):
	text = (text or '').strip()
	if not text:
		return text
	text = text[0].upper() + text[1:]
	return text if text.endswith(('.', '!', '?')) else f'{text}.'


def read_lines(path):
	try:
		return path.read_text().splitlines(keepends=True)
	except FileNotFoundError:
		return []


def parse_lines(lines):
	values, problems = {}, []
	for number, line in enumerate(lines, 1):
		text = line.strip()
		if not text or text.startswith('#'):
			continue
		key, equals, value = text.partition('=')
		if not equals or not key.strip():
			problems.append(f'line {number} of {SETTINGS_FILE} isn\'t a key = value line, so it\'s skipped')
			continue
		values[key.strip()] = value.strip()
	return values, problems


def write_text(text):
	SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
	partial = SETTINGS_FILE.with_name(f'{SETTINGS_FILE.name}.part')
	partial.write_text(text)
	partial.replace(SETTINGS_FILE)


def carry_over(values, migrate, problems):
	# Setups from before this file kept --no-above-fullscreen in build/above-fullscreen, and an update mustn't put their pet back over games.
	try:
		old = OLD_ABOVE_FULLSCREEN.read_text().strip()
	except OSError:
		return values
	if 'above-fullscreen' not in values and old == 'no':
		values = {**values, 'above-fullscreen': 'no'}
		if not migrate:
			return values
		lines = read_lines(SETTINGS_FILE) or [HEADER]
		label = next(setting.label for setting in LAUNCH_SETTINGS if setting.key == 'above-fullscreen')
		lines.append(f'\n# {label} (default: yes)\nabove-fullscreen = no\n')
		try:
			write_text(''.join(lines))
		except OSError as error:
			problems.append(f'couldn\'t carry --no-above-fullscreen over into {SETTINGS_FILE}: {error}')
			return values
	# A runtime from before both builds still goes by the old file, until ./install.sh rebuilds it.
	if migrate and WINEX11.is_symlink():
		OLD_ABOVE_FULLSCREEN.unlink(missing_ok=True)
	return values


def load(migrate=True):
	try:
		values, problems = parse_lines(read_lines(SETTINGS_FILE))
	except OSError as error:
		return {}, [f'couldn\'t read {SETTINGS_FILE}: {error}']
	return carry_over(values, migrate, problems), problems


def write_values(changes, settings):
	values, _ = parse_lines(read_lines(SETTINGS_FILE))
	for key, raw in changes.items():
		if raw is None:
			values.pop(key, None)
		else:
			values[key] = raw
	known = {setting.key for setting in settings}
	blocks = [HEADER]
	for setting in settings:
		if setting.key in values:
			default = format_value(setting, setting.default)
			blocks.append(f'# {setting.label} (default: {default or "empty"})\n{setting.key} = {values[setting.key]}\n')
	unknown = [key for key in values if key not in known]
	if unknown:
		blocks.append('# Not settings tappo-settings knows, kept as they were\n' + ''.join(f'{key} = {values[key]}\n' for key in unknown))
	if len(blocks) == 1:
		SETTINGS_FILE.unlink(missing_ok=True)
		return
	write_text('\n'.join(blocks))


def bridge_settings():
	try:
		result = subprocess.run(
			[sys.executable, '-I', str(BRIDGE), '--dump-options'], capture_output=True, text=True, timeout=30,
		)
	except (OSError, subprocess.TimeoutExpired) as error:
		warn(f'couldn\'t ask the bridge for its options, so they\'re left out: {error}')
		return []
	try:
		options = json.loads(result.stdout)
	except ValueError:
		detail = result.stderr.strip().splitlines()
		warn(f'couldn\'t ask the bridge for its options, so they\'re left out: {detail[-1] if detail else f"exit status {result.returncode}"}')
		return []
	settings = []
	for option in options:
		group, label, unit = BRIDGE_PLACES.get(option['key'], ('advanced', option['key'], ''))
		help_text = f'Off: {option["help"]}' if option['inverted'] else option['help']
		settings.append(Setting(
			option['key'], group, label, option['kind'], option['default'], sentence(help_text), 'bridge',
			choices=tuple(option['choices']), flag=option['flag'], inverted=option['inverted'], unit=unit,
			requires=KEY_REQUIREMENTS.get(option['key']) or GROUP_REQUIREMENTS.get(group, ()),
		))
	return settings


def rank(setting):
	order = KEY_ORDER.index(setting.key) if setting.key in KEY_ORDER else len(KEY_ORDER)
	return GROUP_IDS.index(setting.group), order


def all_settings():
	return sorted([*INTEGRATION_SETTINGS, *LAUNCH_SETTINGS, *bridge_settings()], key=rank)


def find_setting(settings, key):
	for setting in settings:
		if setting.key == key:
			return setting
	keys = ', '.join(setting.key for setting in settings)
	sys.exit(f'tappo-settings: there\'s no setting called {key}; they are {keys}')


def unit_command():
	text = run_quietly('systemctl', '--user', 'cat', UNIT)
	command = ''
	for line in (text or '').splitlines():
		key, equals, value = line.partition('=')
		if equals and key.strip() == 'ExecStart':
			command = value.strip()
	try:
		return shlex.split(command)
	except ValueError:
		return []


def installed_prefix(command):
	for index, token in enumerate(command):
		if token == '--prefix' and index + 1 < len(command):
			return command[index + 1]
		if token.startswith('--prefix='):
			return token.partition('=')[2]
	return os.environ.get('WINEPREFIX') or str(DEFAULT_PREFIX)


def bridge_arguments(command):
	for index, token in enumerate(command):
		if token.endswith('tappo-bridge.py'):
			return command[index + 1:]
	return command


def unit_pins(command, settings):
	flags = {setting.flag: setting for setting in settings if setting.flag}
	pins = {}
	tokens = iter(bridge_arguments(command))
	for token in tokens:
		flag, equals, attached = token.partition('=')
		setting = flags.get(flag)
		if not setting:
			continue
		if setting.kind == 'bool':
			pins[setting.key] = not setting.inverted
			continue
		raw = attached if equals else next(tokens, '')
		if setting.kind == 'list':
			pins[setting.key] = [*pins.get(setting.key, []), raw]
			continue
		try:
			pins[setting.key] = parse_value(setting, raw)
		except ValueError:
			pins[setting.key] = raw
	return pins


def desktop_dir():
	found = (run_quietly('xdg-user-dir', 'DESKTOP') or '').strip()
	return Path(found) if found else HOME / 'Desktop'


def entry_shown(path, hidden_key='NoDisplay'):
	try:
		lines = path.read_text().splitlines()
	except OSError:
		return False
	return f'{hidden_key}=true' not in lines


def kwin_value(group, key):
	found = run_quietly('kreadconfig6', '--file', 'kwinrc', '--group', group, '--key', key)
	return found.rstrip('\n') if found is not None else None


def effect_loaded(effect):
	answer = run_quietly('busctl', '--user', 'call', 'org.kde.KWin', '/Effects', 'org.kde.kwin.Effects', 'isEffectLoaded', 's', effect)
	return (answer or '').split() == ['b', 'true']


def bus_call(service, path, interface, method, signature='', *arguments):
	command = ['busctl', '--user', '--json=short', 'call', service, path, interface, method]
	if signature:
		command += [signature, *map(str, arguments)]
	try:
		result = subprocess.run(command, capture_output=True, text=True, timeout=10)
	except (OSError, subprocess.TimeoutExpired) as error:
		raise OSError(f'busctl failed: {error}') from error
	if result.returncode:
		raise OSError(result.stderr.strip() or f'busctl exited with {result.returncode}')
	return json.loads(result.stdout)['data'] if result.stdout.strip() else None


def kglobalaccel(method, signature, *arguments):
	return bus_call('org.kde.kglobalaccel', '/kglobalaccel', 'org.kde.KGlobalAccel', method, signature, *arguments)


def kwin_scripting(method, signature='', *arguments):
	return bus_call('org.kde.KWin', '/Scripting', 'org.kde.kwin.Scripting', method, signature, *arguments)


def window_open(runtime_dir):
	for path in runtime_dir.glob('tappo-settings-*-status.json'):
		try:
			pid = int(path.name.split('-')[2])
			command = Path(f'/proc/{pid}/cmdline').read_bytes()
		except (ValueError, OSError):
			continue
		if pid != os.getpid() and b'tappo-settings' in command:
			return True
	return False


def raise_window():
	# Wayland lets no app raise another app's window, so KWin does it through a script.
	try:
		if kwin_scripting('isScriptLoaded', 's', RAISE_SCRIPT_NAME)[0]:
			kwin_scripting('unloadScript', 's', RAISE_SCRIPT_NAME)
			# KWin lets go of an unloaded script on its next pass through its event loop, and won't load the name again until then.
			deadline = time.monotonic() + 1
			while kwin_scripting('isScriptLoaded', 's', RAISE_SCRIPT_NAME)[0] and time.monotonic() < deadline:
				time.sleep(0.05)
		if kwin_scripting('loadScript', 'ss', RAISE_SCRIPT, RAISE_SCRIPT_NAME)[0] < 0:
			raise OSError('KWin wouldn\'t load it')
		# KWin reads the file in the background after this returns, so the script stays loaded until the next time.
		kwin_scripting('start')
	except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
		warn(f'couldn\'t bring the open settings window forward, so another one opens: {error}')
		return False
	return True


def settings_shortcut():
	try:
		data = kglobalaccel('shortcutKeys', 'as', len(SETTINGS_SHORTCUT), *SETTINGS_SHORTCUT)
	except (OSError, ValueError, KeyError):
		return '', False
	texts = [shortcut_text(chords[0]) for (chords,) in data[0] if chords and chords[0]]
	if None not in texts:
		return ', '.join(texts), True
	# A key this tool has no name for, like a media key set in System Settings, still has System Settings' own name for it.
	saved = run_quietly('kreadconfig6', '--file', 'kglobalshortcutsrc', '--group', 'services', '--group', SETTINGS_SHORTCUT[0], '--key', '_launch')
	return (saved or '').strip().replace('\t', ', '), True


def change_settings_shortcut(text):
	try:
		if not text:
			kglobalaccel('unregister', 'ss', *SETTINGS_SHORTCUT[:2])
			return None
		code = shortcut_code(text)
		owners = [owner for owner in kglobalaccel('getGlobalShortcutsByKey', 'i', code)[0] if owner[2] != SETTINGS_SHORTCUT[0]]
		if owners:
			action, component = owners[0][1], owners[0][3]
			taken = f'opens {component}' if action == component else f'is {action} in {component}'
			return f'{text} already {taken}, so the shortcut stayed as it was'
		kglobalaccel('doRegister', 'as', len(SETTINGS_SHORTCUT), *SETTINGS_SHORTCUT)
		kglobalaccel('setForeignShortcutKeys', 'asa(ai)', len(SETTINGS_SHORTCUT), *SETTINGS_SHORTCUT, 1, 4, code, 0, 0, 0)
	except (OSError, ValueError, KeyError) as error:
		return f'couldn\'t set the shortcut: {error}'
	return None


def integration_state():
	corners = effect_loaded('kwin4_effect_shapecorners')
	blur_groups = {
		group for effect, group in BLUR_EFFECTS if effect_loaded(effect) and kwin_value(group, 'BlurMatching') == 'false'
	}
	blurred = all(APP_CLASS in (kwin_value(group, 'WindowClasses') or '').splitlines() for group in blur_groups)
	return {
		'menu-entry': (entry_shown(MENU_ENTRY), True),
		'settings-entry': (entry_shown(SETTINGS_ENTRY), True),
		'settings-shortcut': settings_shortcut(),
		'autostart': (entry_shown(AUTOSTART_ENTRY, 'Hidden'), True),
		'desktop-shortcut': ((desktop_dir() / 'wuwa-tappo.desktop').exists(), True),
		'corners-exclusion': (corners and APP_CLASS in (kwin_value('Round-Corners', 'Exclusions') or '').split(','), corners),
		'blur-exclusion': (bool(blur_groups) and blurred, bool(blur_groups)),
	}


def resolve(setting, values, pins, live, problems):
	if setting.applies == 'integration':
		value, available = live[setting.key]
		return {'value': value, 'stored': value, 'source': 'desktop', 'pinned': '', 'shown': '', 'available': available}
	current = {'value': setting.default, 'source': 'default', 'pinned': '', 'shown': '', 'available': True}
	if setting.key in values:
		try:
			current.update(value=parse_value(setting, values[setting.key]), source='file')
		except ValueError as error:
			problems.append(f'{setting.key} = {values[setting.key]} in {SETTINGS_FILE} {error}, so it\'s the default')
	current['stored'] = current['value']
	if setting.key in pins:
		value = pins[setting.key]
		shown = value if isinstance(value, str) else format_value(setting, value)
		current.update(value=value, source='unit', pinned=PINNED_BY_UNIT, shown=shown)
	elif setting.variable and os.environ.get(setting.variable):
		assignment = f'{setting.variable}={os.environ[setting.variable]}'
		current.update(
			source='environment', shown=assignment,
			pinned=f'Set by {assignment} in the environment, which wins over this.',
		)
	return current


def gather(settings, migrate=True):
	values, problems = load(migrate)
	command = unit_command()
	pins = unit_pins(command, settings)
	live = integration_state() if any(setting.applies == 'integration' for setting in settings) else {}
	current = {setting.key: resolve(setting, values, pins, live, problems) for setting in settings}
	integration = {setting.key for setting in INTEGRATION_SETTINGS}
	problems += [f'{key} in {SETTINGS_FILE} is read from the desktop itself, so that line does nothing' for key in values if key in integration]
	# Without the bridge's own list, its settings would all look unknown.
	if any(setting.applies == 'bridge' for setting in settings):
		known = {setting.key for setting in settings} | integration
		problems += [f'{key} in {SETTINGS_FILE} isn\'t a setting, so it\'s left alone' for key in values if key not in known]
	return {'values': values, 'problems': problems, 'prefix': installed_prefix(command), 'current': current}


def shown_value(setting, current):
	if current['shown']:
		return current['shown']
	text = format_value(setting, current['value'])
	if not text:
		return 'none' if setting.kind == 'shortcut' else '(empty)'
	return f'{text} {setting.unit}' if setting.unit else text


def unmet_requirement(setting, current_values):
	if not setting.requires:
		return ''
	key, wanted, note = setting.requires
	return note if key in current_values and current_values[key]['value'] != wanted else ''


def input_status():
	user = pwd.getpwuid(os.getuid())
	try:
		group = grp.getgrnam('input')
	except KeyError:
		return {'text': 'There\'s no input group on this system, so the bridge may not be able to read your keyboards and mice.', 'command': ''}
	if group.gr_gid in os.getgroups():
		return {'text': 'You\'re in the input group, so the bridge can read your keyboards and mice.', 'command': ''}
	if user.pw_name in group.gr_mem or user.pw_gid == group.gr_gid:
		return {'text': 'You\'re in the input group, but this session started before that, so log out and back in for Tappo to hear other apps.', 'command': ''}
	return {
		'text': 'You\'re not in the input group, so Tappo only counts clicks on itself. This adds you, from your next login on:',
		'command': f'sudo usermod -aG input {user.pw_name}',
	}


def tappo_running():
	try:
		return subprocess.run(['pgrep', '-u', str(os.getuid()), '-f', TAPPO_PROCESS], stdout=subprocess.DEVNULL).returncode == 0
	except OSError:
		return False


def make(target, prefix, *variables):
	try:
		result = subprocess.run(
			['make', '--no-print-directory', '-C', str(PROJECT), target, f'WINEPREFIX={prefix}', *variables],
			capture_output=True, text=True, timeout=120,
		)
	except (OSError, subprocess.TimeoutExpired) as error:
		return f'make {target} failed: {error}'
	if result.returncode:
		output = (result.stderr or result.stdout).strip().splitlines()
		return f'make {target} failed: {output[-1] if output else f"exit status {result.returncode}"}'
	return None


def remove(path):
	try:
		path.unlink(missing_ok=True)
	except OSError as error:
		return f'couldn\'t remove {path}: {error}'
	return None


def change_integration(setting, value, prefix):
	switch = 'yes' if value else 'no'
	if setting.key == 'menu-entry':
		return make('menu-entry', prefix, f'MENU_ENTRY={switch}')
	if setting.key == 'settings-entry':
		return make('settings-entry', prefix, f'SETTINGS_ENTRY={switch}')
	if setting.key == 'settings-shortcut':
		return change_settings_shortcut(value)
	if setting.key == 'autostart':
		return make('autostart', prefix) if value else remove(AUTOSTART_ENTRY)
	if setting.key == 'desktop-shortcut':
		return make('desktop-shortcut', prefix) if value else remove(desktop_dir() / 'wuwa-tappo.desktop')
	if setting.key == 'corners-exclusion':
		return make('corners-exclusion' if value else 'remove-corners-exclusion', prefix)
	return make('blur-exclusion' if value else 'remove-blur-exclusion', prefix)


def restart_bridge():
	result = subprocess.run(['systemctl', '--user', 'try-restart', UNIT], capture_output=True, text=True)
	return f'couldn\'t restart the bridge: {result.stderr.strip()}' if result.returncode else None


def apply(changes, settings, state):
	# Changes are typed values; the file only keeps the ones that differ from the defaults.
	by_key = {setting.key: setting for setting in settings}
	file_changes, errors = {}, []
	for key, value in changes.items():
		setting = by_key[key]
		current = state['current'][key]
		if setting.applies == 'integration':
			if value != current['value']:
				errors.append(change_integration(setting, value, state['prefix']))
			continue
		raw = None if value == setting.default else format_value(setting, value)
		if (key in state['values']) == (raw is not None) and current['stored'] == value:
			continue
		file_changes[key] = raw
	if file_changes:
		try:
			write_values(file_changes, settings)
		except OSError as error:
			return False, [f'couldn\'t write {SETTINGS_FILE}: {error}']
	applies = {by_key[key].applies for key in file_changes}
	if 'bridge' in applies:
		errors.append(restart_bridge())
	return 'launch' in applies, [error for error in errors if error]


def start_tappo(prefix):
	# Started from here directly, Tappo would live in this tool's cgroup, and System Monitor would list it under this instead of as an app.
	if shutil.which('kstart') and MENU_ENTRY.exists():
		started = subprocess.run(['kstart', '--application', 'wuwa-tappo'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
		if started.returncode == 0:
			return None
	try:
		subprocess.Popen(
			[str(TAPPO_LAUNCH)], env={**os.environ, 'WINEPREFIX': prefix}, stdin=subprocess.DEVNULL,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
		)
	except OSError as error:
		return f'couldn\'t start Tappo: {error}'
	return None


def quit_tappo():
	subprocess.run([str(TAPPO_QUIT)], stdout=subprocess.DEVNULL)
	# tappo-quit returns once Wine has answered, which can be a moment before the last process is gone, and the launcher only swaps builds once it is.
	deadline = time.monotonic() + 10
	while tappo_running() and time.monotonic() < deadline:
		time.sleep(0.25)
	return 'Tappo didn\'t quit' if tappo_running() else None


def restart_tappo(prefix):
	if tappo_running() and quit_tappo():
		return 'Tappo didn\'t quit, so it wasn\'t started again'
	error = restart_bridge()
	return error or start_tappo(prefix)


def collect_report():
	target = HOME / f'wuwa-tappo-report-{time.strftime("%Y-%m-%d")}.txt'
	try:
		result = subprocess.run(
			[sys.executable, '-I', str(REPORT), '--no-open', '-o', str(target)], stdin=subprocess.DEVNULL, capture_output=True,
			text=True, timeout=180,
		)
	except (OSError, subprocess.TimeoutExpired) as error:
		return f'report.py failed: {error}'
	if result.returncode:
		output = (result.stderr or result.stdout).strip().splitlines()
		return f'report.py failed: {output[-1] if output else f"exit status {result.returncode}"}'
	try:
		subprocess.Popen(['xdg-open', str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
	except OSError:
		return f'The report is in {target}.'
	return None


def ask(question, default=False):
	hint = '[Y/n]' if default else '[y/N]'
	answer = prompt(f'{question} {hint} ')
	if not answer:
		return default
	return answer.lower().startswith('y')


def prompt(text):
	try:
		return input(text).strip()
	except EOFError:
		return None


def offer_restart(restart, prefix):
	if not tappo_running():
		return
	if restart is None:
		restart = sys.stdin.isatty() and ask('Tappo is running, and this takes effect when it next starts. Restart it now?', True)
	if not restart:
		print('That takes effect the next time Tappo starts.')
		return
	error = restart_tappo(prefix)
	if error:
		sys.exit(f'tappo-settings: {error}')
	print('Restarted Tappo.')


def print_shell():
	values, problems = load()
	for problem in problems:
		warn(problem)
	resolved = {}
	for setting in LAUNCH_SETTINGS:
		resolved[setting.key] = setting.default
		if setting.key not in values:
			continue
		try:
			resolved[setting.key] = parse_value(setting, values[setting.key])
		except ValueError as error:
			warn(f'{setting.key} = {values[setting.key]} in {SETTINGS_FILE} {error}, so it\'s {format_value(setting, setting.default)}')
	print(f'tappo_winex11=winex11.so.{"above" if resolved["above-fullscreen"] else "below"}')
	print(f'tappo_huge_pages={int(resolved["huge-pages"])}')
	print(f'tappo_explicit_sync={int(resolved["explicit-sync"])}')
	print(f'tappo_malloc_arenas={resolved["malloc-arenas"]}')
	print(f'tappo_wine_debug={shlex.quote(resolved["wine-debug"])}')
	print(f'tappo_quit_timeout={resolved["quit-timeout"]:g}')


def show(settings):
	state = gather(settings)
	for problem in state['problems']:
		warn(problem)
	for group, title in GROUPS:
		rows = [setting for setting in settings if setting.group == group and state['current'][setting.key]['available']]
		if not rows:
			continue
		print(f'\n{title}')
		width = max(len(setting.key) for setting in rows)
		for setting in rows:
			current = state['current'][setting.key]
			source = SOURCES[current['source']]
			print(f'  {setting.key.ljust(width)}  {shown_value(setting, current)}{f"  ({source})" if source else ""}')
	status = input_status()
	print(f'\n{status["text"]} {status["command"]}'.rstrip())
	print(f'\nSettings file: {SETTINGS_FILE}{"" if SETTINGS_FILE.exists() else " (not there yet, so everything above is a default)"}')


def get(settings, key):
	setting = find_setting(settings, key)
	print(shown_value(setting, gather(settings)['current'][key]))


def change(settings, changes, restart):
	state = gather(settings)
	for key in changes:
		current = state['current'][key]
		if not current['available']:
			sys.exit(f'tappo-settings: {key} doesn\'t apply here')
		if current['pinned']:
			warn(f'{key}: {current["pinned"]} So this is saved, but only applies once that\'s gone.')
	launch_changed, errors = apply(changes, settings, state)
	for error in errors:
		warn(error)
	after = gather(settings)['current']
	for key in changes:
		setting = find_setting(settings, key)
		print(f'{key} = {shown_value(setting, after[key])}')
	if launch_changed:
		offer_restart(restart, state['prefix'])
	if errors:
		sys.exit(1)


def set_command(settings, key, raw, restart):
	setting = find_setting(settings, key)
	try:
		value = parse_value(setting, raw)
	except ValueError as error:
		sys.exit(f'tappo-settings: {key} {error}')
	change(settings, {key: value}, restart)


def reset_command(settings, keys, everything, restart):
	if everything:
		values, _ = load()
		chosen = [setting for setting in settings if setting.applies != 'integration' and setting.key in values]
		if not chosen:
			print('Everything is at its default already.')
			return
	elif keys:
		chosen = [find_setting(settings, key) for key in keys]
	else:
		sys.exit('tappo-settings: name the settings to reset, or --all for every one in the settings file')
	change(settings, {setting.key: setting.default for setting in chosen}, restart)


def wrapped(text):
	width = min(100, shutil.get_terminal_size().columns - 2)
	return textwrap.fill(text, width=width, initial_indent='  ', subsequent_indent='  ')


def menu_value(setting):
	if setting.kind == 'bool':
		answer = prompt('Yes or no? Enter keeps it, d puts back the default: ')
	elif setting.kind == 'choice':
		for number, choice in enumerate(setting.choices, 1):
			print(f'  {number}  {choice}')
		answer = prompt('Pick one. Enter keeps it, d puts back the default: ')
		if answer and answer.isdigit() and 1 <= int(answer) <= len(setting.choices):
			answer = setting.choices[int(answer) - 1]
	elif setting.kind == 'list':
		answer = prompt('Names separated by commas. Enter keeps it, d puts back the default, - empties it: ')
	elif setting.kind == 'text':
		answer = prompt('New value. Enter keeps it, d puts back the default, - empties it: ')
	elif setting.kind == 'shortcut':
		answer = prompt('A shortcut like Meta+Ctrl+T. Enter keeps it, - removes it: ')
	else:
		answer = prompt('New value. Enter keeps it, d puts back the default: ')
	if not answer:
		return None
	if answer == 'd':
		return setting.default
	if answer == '-' and setting.kind in ('list', 'text', 'shortcut'):
		answer = ''
	try:
		return parse_value(setting, answer)
	except ValueError as error:
		print(f'That {error}, so nothing changed.')
		return None


def menu_setting(settings, setting, state):
	current = state['current'][setting.key]
	print(f'\n{setting.label}')
	print(wrapped(setting.help))
	print(f'  Now {shown_value(setting, current)}, by default {format_value(setting, setting.default) or "empty"}.')
	for note in (current['pinned'], unmet_requirement(setting, state['current'])):
		if note:
			print(wrapped(note))
	value = menu_value(setting)
	if value is None:
		return
	launch_changed, errors = apply({setting.key: value}, settings, state)
	for error in errors:
		print(f'  {error}')
	if launch_changed:
		offer_restart(None, state['prefix'])


def menu_group(settings, group, title):
	while True:
		state = gather(settings)
		rows = [setting for setting in settings if setting.group == group and state['current'][setting.key]['available']]
		print(f'\n{title}\n')
		for number, setting in enumerate(rows, 1):
			current = state['current'][setting.key]
			notes = ', '.join(note for note in (TAGS[setting.applies], 'pinned' if current['pinned'] else '') if note)
			print(f'  {number:>2}  {setting.label}: {shown_value(setting, current)}{f"  ({notes})" if notes else ""}')
		if group == 'integration':
			status = input_status()
			print(f'\n{wrapped(status["text"])}')
			if status['command']:
				print(f'    {status["command"]}')
		print('\n   b  Back')
		answer = prompt('\nPick a setting: ')
		if answer is None or answer in ('b', 'q'):
			return
		if answer.isdigit() and 1 <= int(answer) <= len(rows):
			menu_setting(settings, rows[int(answer) - 1], state)


def run_menu(settings):
	if not sys.stdin.isatty():
		sys.exit('tappo-settings: the menu needs a terminal; tappo-settings show, get and set work without one')
	state = gather(settings)
	for problem in state['problems']:
		warn(problem)
	groups = [(group, title) for group, title in GROUPS if any(setting.group == group for setting in settings)]
	while True:
		print('\nWuwa Tappo settings\n')
		for number, (_, title) in enumerate(groups, 1):
			print(f'  {number}  {title}')
		print('  q  Quit')
		answer = prompt('\nPick a group: ')
		if answer is None or answer == 'q':
			return
		if answer.isdigit() and 1 <= int(answer) <= len(groups):
			menu_group(settings, *groups[int(answer) - 1])


def qt_path(query):
	for tool in ('qtpaths6', 'qtpaths-qt6', 'qtpaths', '/usr/lib/qt6/bin/qtpaths', '/usr/lib64/qt6/bin/qtpaths'):
		if not shutil.which(tool):
			continue
		# A plain qtpaths can be Qt 5's, whose qml can't read this window.
		if not (run_quietly(tool, '--qt-version') or '').startswith('6.'):
			continue
		found = (run_quietly(tool, '--query', query) or '').strip()
		if found:
			return Path(found)
	return None


def find_qml():
	bins = qt_path('QT_INSTALL_BINS')
	candidates = (
		bins / 'qml' if bins else None, shutil.which('qml6'), shutil.which('qml-qt6'), '/usr/lib/qt6/bin/qml',
		'/usr/lib64/qt6/bin/qml',
	)
	for candidate in candidates:
		if candidate and os.access(candidate, os.X_OK):
			return str(candidate)
	return None


def window_style():
	if os.environ.get('QT_QUICK_CONTROLS_STYLE'):
		return os.environ['QT_QUICK_CONTROLS_STYLE']
	modules = qt_path('QT_INSTALL_QML')
	if modules and (modules / 'org' / 'kde' / 'desktop').is_dir():
		return 'org.kde.desktop'
	# Basic, Qt's own fallback, looks out of place on every desktop.
	return 'Fusion'


def window_setting(setting, current):
	requires = None
	if setting.requires:
		key, wanted, note = setting.requires
		requires = {'key': key, 'value': 'yes' if wanted else 'no', 'note': note}
	return {
		'key': setting.key, 'group': setting.group, 'label': setting.label, 'kind': setting.kind,
		'choices': list(setting.choices), 'unit': setting.unit, 'help': setting.help, 'tag': TAGS[setting.applies],
		'value': format_value(setting, current['value']), 'default': format_value(setting, setting.default),
		'pinned': current['pinned'], 'available': current['available'], 'requires': requires,
		'restartsTappo': setting.applies == 'launch',
	}


def clock(seconds):
	if time.strftime('%Y-%m-%d', time.localtime(seconds)) == time.strftime('%Y-%m-%d'):
		return time.strftime('%H:%M', time.localtime(seconds))
	return time.strftime('%-d %b at %H:%M', time.localtime(seconds))


def tappo_details():
	found = (run_quietly('pgrep', '-u', str(os.getuid()), '-o', '-f', TAPPO_PROCESS) or '').split()
	if not found:
		return None
	details = {'pid': int(found[0]), 'version': '', 'started': ''}
	try:
		details['started'] = clock(os.stat(f'/proc/{found[0]}').st_mtime)
	except OSError:
		pass
	# Tappo's own exe carries no version Wine shows, but WebView2 is started with it.
	webview = run_quietly('pgrep', '-u', str(os.getuid()), '-a', '-f', 'webview-exe-version=') or ''
	for word in webview.split():
		if word.startswith('--webview-exe-version='):
			details['version'] = word.split('=', 1)[1]
			break
	return details


def bridge_state():
	found = run_quietly('systemctl', '--user', 'show', UNIT, '-p', 'ActiveState', '-p', 'ActiveEnterTimestamp')
	fields = dict(line.split('=', 1) for line in (found or '').splitlines() if '=' in line)
	since = ''
	stamp = fields.get('ActiveEnterTimestamp', '').split()
	if len(stamp) >= 3:
		try:
			since = clock(time.mktime(time.strptime(f'{stamp[1]} {stamp[2]}', '%Y-%m-%d %H:%M:%S')))
		except ValueError:
			pass
	return fields.get('ActiveState', 'unknown'), since


def build_row(tappo):
	values, _ = load(migrate=False)
	setting = find_setting(LAUNCH_SETTINGS, 'above-fullscreen')
	try:
		wanted = parse_value(setting, values['above-fullscreen']) if 'above-fullscreen' in values else setting.default
	except ValueError:
		wanted = setting.default
	words = {True: 'Over fullscreen games', False: 'Under fullscreen games'}
	row = {'id': 'build', 'label': 'Fullscreen games', 'state': 'good', 'action': '', 'actionText': '', 'command': ''}
	if not WINEX11.is_symlink():
		return {**row, 'state': 'warn', 'text': 'This runtime is from before tappo-settings and only has one build. make runtime brings it up to date, with Tappo closed.'}
	active = not os.readlink(WINEX11).endswith('.below')
	if active == wanted:
		return {**row, 'text': f'{words[active]}, as set on the Fullscreen page.'}
	if not tappo:
		return {**row, 'state': 'warn', 'text': f'{words[wanted]} from when Tappo next starts.'}
	return {
		**row, 'state': 'warn', 'text': f'{words[active]} until Tappo restarts, then {words[wanted].lower()}.',
		'action': 'restart-tappo', 'actionText': 'Restart Tappo',
	}


def runtime_row():
	row = {'id': 'runtime', 'label': 'Wine runtime', 'action': '', 'actionText': '', 'command': ''}
	if not RUNTIME_STAMP.exists():
		return {**row, 'state': 'bad', 'text': 'Not built. make runtime in the project folder builds it.'}
	version = (run_quietly(str(RUNTIME_WINE), '--version') or 'wine').strip().replace('wine-', 'Wine ')
	return {**row, 'state': 'good', 'text': f'{version}, patched {clock(RUNTIME_STAMP.stat().st_mtime)}.'}


def recent_output(*arguments, drop=()):
	found = run_quietly('journalctl', '--user', '--no-pager', '--no-hostname', '-o', 'short', '-n', str(LOG_LINES * 3), *arguments)
	lines = [line for line in (found or '').splitlines() if not any(word in line for word in drop)]
	return '\n'.join(lines[-LOG_LINES:])


def status(prefix):
	tappo = tappo_details()
	if tappo:
		version = f'Version {tappo["version"]}, s' if tappo['version'] else 'S'
		hero = {'running': True, 'title': 'Wuwa Tappo is running', 'text': f'{version}tarted at {tappo["started"]}.' if tappo['started'] else ''}
	else:
		hero = {'running': False, 'title': 'Wuwa Tappo isn\'t running', 'text': 'Start it here, or from Wuwa Tappo in the app menu.'}
	state, since = bridge_state()
	bridge = {'id': 'bridge', 'label': 'Input bridge', 'action': 'restart-bridge', 'actionText': 'Restart', 'command': ''}
	if state == 'active':
		waiting = '' if tappo else ', waiting for Tappo to start'
		bridge.update(state='good', text=f'Running since {since}{waiting}.' if since else f'Running{waiting}.')
	elif state in ('activating', 'reloading'):
		bridge.update(state='warn', text='Starting.')
	elif state == 'failed':
		bridge.update(state='bad', text='Stopped after an error. Its output below says why.')
	else:
		bridge.update(state='bad', text='Not running, so Tappo only hears clicks on itself. Restarting it starts it again.')
	access = input_status()
	keyboards = {
		'id': 'input', 'label': 'Keyboards and mice', 'state': 'warn' if access['command'] else 'good',
		'text': access['text'], 'command': access['command'], 'action': '', 'actionText': '',
	}
	if 'log out' in access['text'] or 'no input group' in access['text']:
		keyboards['state'] = 'warn'
	files = [
		{'label': 'Settings file', 'path': str(SETTINGS_FILE), 'folder': str(SETTINGS_FILE.parent), 'there': SETTINGS_FILE.exists()},
		{'label': 'Wine prefix', 'path': str(prefix), 'folder': str(prefix), 'there': Path(prefix).is_dir()},
		{'label': 'Project folder', 'path': str(PROJECT), 'folder': str(PROJECT), 'there': True},
	]
	# Linux Settings on Tappo's own entry starts this tool inside Tappo's app unit, so its lines are dropped from Tappo's.
	tappo_output = recent_output('-u', TAPPO_UNITS, drop=(' python3[', ' qml[')) or recent_output('-t', 'wuwa-tappo')
	return {
		'tappo': hero,
		'rows': [bridge, build_row(tappo), runtime_row(), keyboards],
		'files': files,
		'logs': {'bridge': recent_output('-u', UNIT), 'tappo': tappo_output},
	}


def write_json(path, data):
	# The status thread and the request loop both write, so each gets its own partial file.
	partial = path.with_name(f'{path.name}.{threading.get_ident()}.part')
	partial.write_text(json.dumps(data))
	partial.replace(path)


def write_window_data(path, settings, revision, errors):
	state = gather(settings)
	data = {
		'revision': revision,
		'tappoRunning': tappo_running(),
		'icon': TAPPO_ICON.as_uri() if TAPPO_ICON.exists() else '',
		'groups': [
			{'id': 'status', 'title': 'Status'},
			*({'id': group, 'title': title} for group, title in GROUPS if any(setting.group == group for setting in settings)),
		],
		'settings': [window_setting(setting, state['current'][setting.key]) for setting in settings],
		'input': input_status(),
		'errors': [*errors, *state['problems']],
		'keyNames': {str(code): name for code, name in QT_KEY_NAMES.items()},
	}
	write_json(path, data)


def window_request(request, settings):
	state = gather(settings)
	by_key = {setting.key: setting for setting in settings}
	changes, errors = {}, []
	for key, raw in (request.get('set') or {}).items():
		setting = by_key.get(key)
		if not setting:
			errors.append(f'{key} isn\'t a setting')
			continue
		try:
			changes[key] = parse_value(setting, str(raw))
		except ValueError as error:
			errors.append(f'{setting.label}: {error}')
	launch_changed, apply_errors = apply(changes, settings, state)
	errors += apply_errors
	if request.get('restart') and tappo_running():
		error = restart_tappo(state['prefix'])
		if error:
			errors.append(error)
	actions = {
		'restart-tappo': lambda: restart_tappo(state['prefix']),
		'start-tappo': lambda: start_tappo(state['prefix']),
		'quit-tappo': quit_tappo,
		'restart-bridge': restart_bridge,
		'report': collect_report,
	}
	action = actions.get(request.get('action'))
	if action:
		error = action()
		if error:
			errors.append(error)
	return errors


def run_window(settings):
	qml = find_qml()
	if not qml:
		if sys.stdin.isatty():
			return run_menu(settings)
		sys.exit('tappo-settings: Qt 6\'s qml tool isn\'t installed, so the window can\'t open; run tappo-settings menu in a terminal')
	runtime_dir = Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir())
	# Tappo's menu, the shortcut and the app menu all open it, so one that's already open comes forward instead.
	if window_open(runtime_dir) and raise_window():
		return
	data_path = runtime_dir / f'tappo-settings-{os.getpid()}.json'
	status_path = runtime_dir / f'tappo-settings-{os.getpid()}-status.json'
	revision = 0
	write_window_data(data_path, settings, revision, [])
	prefix = installed_prefix(unit_command())
	write_json(status_path, status(prefix))
	stopping = threading.Event()

	# Tappo and the bridge start and stop on their own, so the Status page reads a file this keeps current.
	def keep_status():
		while not stopping.wait(STATUS_SECONDS):
			try:
				write_json(status_path, status(prefix))
			except OSError:
				pass

	threading.Thread(target=keep_status, daemon=True).start()
	rules = os.environ.get('QT_LOGGING_RULES')
	environment = {
		**os.environ,
		'QT_QUICK_CONTROLS_STYLE': window_style(),
		'QML_XHR_ALLOW_FILE_READ': '1',
		# The window's changes come back as console.info lines on stderr, and Qt would send them to the journal instead when started from a menu.
		'QT_FORCE_STDERR_LOGGING': '1',
		'QT_MESSAGE_PATTERN': '%{message}',
		# Some distros turn these off in qtlogging.ini.
		'QT_LOGGING_RULES': f'{rules + ";" if rules else ""}qml.info=true;js.info=true',
	}
	process = subprocess.Popen(
		[qml, '--apptype', 'widget', str(WINDOW), '--', str(data_path), str(status_path)], stderr=subprocess.PIPE, text=True,
		env=environment,
	)
	try:
		for line in process.stderr:
			if not line.startswith(WINDOW_MARKER):
				sys.stderr.write(line)
				continue
			try:
				request = json.loads(line[len(WINDOW_MARKER):])
			except ValueError:
				continue
			errors = window_request(request, settings)
			for error in errors:
				warn(error)
			revision += 1
			write_window_data(data_path, settings, revision, errors)
	finally:
		process.wait()
		stopping.set()
		data_path.unlink(missing_ok=True)
		status_path.unlink(missing_ok=True)
	if process.returncode and not sys.stderr.isatty():
		try:
			subprocess.run([
				'notify-send', '-a', 'Wuwa Tappo', 'Wuwa Tappo Settings',
				'The settings window closed with an error. tappo-settings window in a terminal shows why.',
			])
		except OSError:
			pass


def can_open_window():
	return bool(os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY')) and find_qml() is not None


def parse_arguments():
	parser = argparse.ArgumentParser(
		prog='tappo-settings',
		description='Change the Linux side of Wuwa Tappo: the bridge, the launcher and the desktop entries. '
		'With no command it opens the settings window, or the menu in a terminal where the window can\'t open.',
	)
	commands = parser.add_subparsers(dest='command', metavar='command')
	commands.add_parser('window', help='open the settings window')
	commands.add_parser('menu', help='change settings from a menu in the terminal')
	commands.add_parser('show', help='list every setting, its value and where that comes from')
	get_parser = commands.add_parser('get', help='print one setting\'s value')
	get_parser.add_argument('key')
	set_parser = commands.add_parser('set', help='change one setting and apply it')
	set_parser.add_argument('key')
	set_parser.add_argument('value', help='yes or no for switches, a list separated by commas for ignore, a shortcut like Meta+Ctrl+T, \'\' for empty')
	reset_parser = commands.add_parser('reset', help='put settings back to their defaults')
	reset_parser.add_argument('keys', nargs='*', metavar='key')
	reset_parser.add_argument('--all', action='store_true', help='every setting in the settings file; desktop integration stays as it is')
	for command in (set_parser, reset_parser):
		restarting = command.add_mutually_exclusive_group()
		restarting.add_argument('--restart', action='store_true', default=None, help='restart Tappo without asking, if the change needs it and Tappo is running')
		restarting.add_argument('--no-restart', dest='restart', action='store_false', default=None, help='leave Tappo running; the change applies when it next starts')
	commands.add_parser('restart-tappo', help='quit Tappo if it\'s running, restart the bridge and start Tappo')
	commands.add_parser('shell', help='print the launcher\'s settings as shell assignments, for tappo-launch and tappo-quit')
	commands.add_parser('has-window', help='exit with 0 if Qt 6\'s qml tool is there to open the window')
	return parser.parse_args()


def main():
	arguments = parse_arguments()
	command = arguments.command
	if command == 'shell':
		return print_shell()
	if command == 'has-window':
		sys.exit(0 if find_qml() else 1)
	if command == 'restart-tappo':
		error = restart_tappo(installed_prefix(unit_command()))
		if error:
			sys.exit(f'tappo-settings: {error}')
		return None
	settings = all_settings()
	if command is None:
		command = 'window' if can_open_window() else 'menu'
	if command == 'window':
		return run_window(settings)
	if command == 'menu':
		return run_menu(settings)
	if command == 'show':
		return show(settings)
	if command == 'get':
		return get(settings, arguments.key)
	if command == 'set':
		return set_command(settings, arguments.key, arguments.value, arguments.restart)
	return reset_command(settings, arguments.keys, arguments.all, arguments.restart)


if __name__ == '__main__':
	try:
		main()
	except KeyboardInterrupt:
		sys.exit(130)

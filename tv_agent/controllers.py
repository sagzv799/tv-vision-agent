from __future__ import annotations
import io
import re
import subprocess
from abc import ABC, abstractmethod
from PIL import Image, ImageDraw, ImageFont

ACTIONS = ('UP', 'DOWN', 'LEFT', 'RIGHT', 'OK', 'BACK')
KEYCODES = {'UP': 19, 'DOWN': 20, 'LEFT': 21, 'RIGHT': 22, 'OK': 23, 'BACK': 4}

class TVController(ABC):
    @abstractmethod
    def screenshot(self) -> bytes: ...
    @abstractmethod
    def press(self, action: str) -> None: ...
    @abstractmethod
    def launch(self, package: str) -> None: ...
    def force_stop(self, package: str) -> None:
        """Kill the app so the next launch starts from a known screen. Optional."""
    def is_playing(self, package: str) -> bool | None:
        """True/False if the device can report media playback state for the app, None if unknown."""
        return None
    def foreground_package(self) -> str | None:
        """Package of the app currently on screen, None if unknown."""
        return None

def parse_media_session_playing(dumpsys: str, package: str) -> bool | None:
    """Parse `dumpsys media_session`: True if any session of `package` is PLAYING (state=3),
    False if it reports states but none playing, None if it reports no playback state at all."""
    current, states = None, []
    for line in dumpsys.splitlines():
        m = re.search(r'\bpackage=(\S+)', line)
        if m:
            current = m.group(1)
        elif current == package:
            s = re.search(r'state=PlaybackState \{state=(\d+)', line)
            if s:
                states.append(int(s.group(1)))
    if not states:
        return None
    return 3 in states

class ADBController(TVController):
    # Phone-style apps register LAUNCHER; some TV-only apps register only LEANBACK_LAUNCHER.
    LAUNCH_CATEGORIES = ('android.intent.category.LAUNCHER', 'android.intent.category.LEANBACK_LAUNCHER')

    def __init__(self, serial: str | None = None):
        self.prefix = ['adb'] + (['-s', serial] if serial else [])
    def launch(self, package: str) -> None:
        installed = subprocess.run(self.prefix + ['shell', 'pm', 'path', package], capture_output=True, text=True, timeout=15)
        if 'package:' not in installed.stdout:
            raise RuntimeError(f'App not installed on device: {package}')
        for category in self.LAUNCH_CATEGORIES:
            out = subprocess.run(self.prefix + ['shell', 'monkey', '-p', package, '-c', category, '1'],
                                 capture_output=True, text=True, timeout=30)
            if 'Events injected: 1' in out.stdout:
                return
        raise RuntimeError(f'Could not find a launchable activity for {package}')
    def force_stop(self, package: str) -> None:
        subprocess.run(self.prefix + ['shell', 'am', 'force-stop', package], check=True, timeout=15)
    def is_playing(self, package: str) -> bool | None:
        out = subprocess.run(self.prefix + ['shell', 'dumpsys', 'media_session'], capture_output=True, text=True, timeout=20)
        return parse_media_session_playing(out.stdout, package)
    def foreground_package(self) -> str | None:
        out = subprocess.run(self.prefix + ['shell', 'dumpsys', 'window'], capture_output=True, text=True, timeout=20)
        m = re.search(r'mCurrentFocus=Window\{\S+ \S+ ([\w.]+)/', out.stdout)
        return m.group(1) if m else None
    def screenshot(self) -> bytes:
        data = subprocess.check_output(self.prefix + ['exec-out', 'screencap', '-p'], timeout=25)
        if not data.startswith(b'\x89PNG'):
            # Apps with protected (FLAG_SECURE) windows make screencap return nothing.
            raise RuntimeError('Screen capture returned no image (%d bytes). The foreground app likely '
                               'blocks screenshots; try a different app or screen.' % len(data))
        return data
    def press(self, action: str) -> None:
        if action not in KEYCODES:
            raise ValueError(f'Unsupported action: {action}')
        subprocess.run(self.prefix + ['shell', 'input', 'keyevent', str(KEYCODES[action])], check=True, timeout=15)

class DemoController(TVController):
    """Deterministic simulated TV, no device required."""
    def __init__(self):
        self.screen = 'HOME'
        self.focus = 0
        self.items = ['Home', 'Movies', 'Search', 'Settings']
    def launch(self, package: str) -> None:
        """Simulate opening an app: shows '<package> SCREEN'; BACK returns home."""
        self.screen, self.focus = package, 0
    def press(self, action: str) -> None:
        if action not in ACTIONS:
            raise ValueError(action)
        if action == 'BACK':
            self.screen, self.focus = 'HOME', 0
        elif self.screen == 'HOME':
            if action == 'RIGHT': self.focus = min(len(self.items)-1, self.focus+1)
            elif action == 'LEFT': self.focus = max(0, self.focus-1)
            elif action == 'OK': self.screen = self.items[self.focus].upper()
        elif action == 'OK' and self.screen != 'SEARCH':
            self.screen = 'HOME'
    def screenshot(self) -> bytes:
        im = Image.new('RGB', (960, 540), '#0e1525')
        d = ImageDraw.Draw(im)
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 26) if __import__('os').path.exists('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf') else ImageFont.load_default(26)
        title_font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 43) if __import__('os').path.exists('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf') else ImageFont.load_default(43)
        d.text((44, 30), 'TV Vision Agent | Demo TV', font=title_font, fill='white')
        if self.screen == 'HOME':
            d.text((44, 116), 'Use LEFT / RIGHT to select, OK to open', font=font, fill='#b9c6d8')
            for i, item in enumerate(self.items):
                x = 42 + i*225
                selected = i == self.focus
                d.rounded_rectangle((x, 200, x+207, 327), radius=16, fill='#1c3658' if selected else '#202c40', outline='#73f3b4' if selected else '#50617a', width=6 if selected else 2)
                d.text((x+20, 241), item, font=font, fill='white')
            d.text((44, 410), f'Focused item: {self.items[self.focus]}', font=font, fill='#73f3b4')
        else:
            d.text((44, 145), f'{self.screen} SCREEN', font=title_font, fill='#73f3b4')
            if self.screen == 'SEARCH':
                d.rounded_rectangle((44, 235, 860, 315), radius=12, outline='#b8c5d8', width=3)
                d.text((65, 255), 'Search movies, shows and channels...', font=font, fill='#b8c5d8')
            else:
                d.text((44, 250), 'Press BACK to return home', font=font, fill='white')
        output = io.BytesIO()
        im.save(output, format='PNG')
        return output.getvalue()

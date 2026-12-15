# -*- mode: python ; coding: utf-8 -*-
# Build:  py -3 -m PyInstaller ViajanteUp.spec --noconfirm
# Output: dist\ViajanteUp\ViajanteUp.exe  (one folder: copy assets\ and bin\ next to it,
#         plus client_secret.json and app_keys.json when building a release)
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for pkg in ('googleapiclient', 'google_auth_oauthlib', 'google_auth_httplib2',
            'customtkinter', 'tkinterdnd2'):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
hiddenimports += ['PIL', 'PIL.Image', 'PIL.ImageTk', 'PIL.ImageGrab']
# Modules imported lazily (inside functions) are not seen by the analyser.
hiddenimports += [
    'appdata', 'i18n', 'i18n_pt', 'paths', 'atomic', 'errorlog', 'durations',
    'manifest_lock', 'token_health', 'planner', 'ai', 'localization_sync',
    'long_upload', 'meta_upload', 'public_link', 'reels_queue',
    'facebook_queue', 'tiktok_upload', 'tiktok_queue', 'upload_short',
    'ui', 'ui.welcome', 'ui.shell', 'ui.pages', 'ui.common', 'ui.theme',
    'ui.tokens', 'ui.uithread', 'ui.toast', 'ui.confirm', 'ui.dialogs',
    'ui.settings', 'ui.tab_settings', 'ui.tabbar', 'ui.icons', 'ui.thumbs',
    'ui.player', 'ui.errors_view', 'ui.queue_hub', 'ui.schedule_data',
    'ui.tab_all', 'ui.tab_feed', 'ui.tab_queue', 'ui.tab_calendar',
    'ui.tab_history', 'ui.tab_dashboard', 'ui.tab_overview', 'ui.tab_library',
    'ui.tab_library_long', 'ui.tab_long', 'ui.tab_meta', 'ui.tab_tiktok',
    'ui.tiktok_post', 'app_keys',
]

a = Analysis(['gui.py'], pathex=[], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
             runtime_hooks=[], excludes=['numpy'], noarchive=False, optimize=0)
# googleapiclient ships ~100 MB of discovery documents for every Google API;
# the app only builds youtube v3, so keep just that one.
def _keep(dest):
    d = dest.replace('\\', '/')
    return 'discovery_cache/documents/' not in d or d.endswith('/youtube.v3.json')
a.datas = [t for t in a.datas if _keep(t[0])]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ViajanteUp',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False, argv_emulation=False,
          target_arch=None, codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               upx_exclude=[], name='ViajanteUp')

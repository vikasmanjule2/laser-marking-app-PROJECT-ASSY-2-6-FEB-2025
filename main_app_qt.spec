# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main_app_qt.py'],
    pathex=[],
    binaries=[],
    datas=[('settings.json', '.'), ('alarm_history.json', '.'), ('lvdt_config.json', '.'), ('mes_field_config.json', '.'), ('performance_config.json', '.'), ('performance_config_optimized.json', '.'), ('tab_access_config.json', '.'), ('tags.json', '.'), ('users.json', '.'), ('alarms_config.json', '.'), ('auto_mode_config.json', '.'), ('label_design_config.json', '.'), ('lamp_config.json', '.'), ('camera_program_mapping.json', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='main_app_qt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

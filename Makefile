WINEPREFIX ?= $(HOME)/Games/wuwa-tappo
WINE_PACKAGE := wine-11.20-1-x86_64.pkg.tar.zst
WINE_PACKAGE_URL ?= https://archive.archlinux.org/packages/w/wine/$(WINE_PACKAGE)
WINE_PACKAGE_SHA256 := 6dfd8bcc9b370de2942732a36d730e1b18a141218975315da816c8326c237644
OLE32_SHA256 := 338998d7dc5c19c4977d2501f628463db63e89177d40558d2349f964f1352a31
RUNTIME := build/wine-runtime
RUNTIME_STAMP := $(RUNTIME)/.patched
WINE := $(CURDIR)/$(RUNTIME)/bin/wine
WINESERVER := $(CURDIR)/$(RUNTIME)/bin/wineserver
WINE_ENV := WINEPREFIX="$(WINEPREFIX)" WINEDEBUG=-all
WEBVIEW2_INSTALLER ?=
TAPPO_INSTALLER ?=
UNIT_DIR := $(HOME)/.config/systemd/user
APPLICATIONS := $(HOME)/.local/share/applications
AUTOSTART := $(HOME)/.config/autostart
LOGOUT_SCRIPTS := $(HOME)/.config/plasma-workspace/shutdown
ICONS := $(HOME)/.local/share/icons/hicolor
BIN_DIR := $(HOME)/.local/bin
WINE_ICON ?= $(firstword $(wildcard $(ICONS)/256x256/apps/*_WuwaTappo.0.png))
DESKTOP_DIR ?= $(shell xdg-user-dir DESKTOP 2> /dev/null || echo "$(HOME)/Desktop")
# MENU_ENTRY ?= yes
# ABOVE_FULLSCREEN ?= $(or $(shell cat build/above-fullscreen 2> /dev/null),yes)
# A hidden entry stays hidden unless told otherwise, since autostart and the desktop shortcut rewrite it too.
MENU_ENTRY ?= $(if $(shell grep -sx 'NoDisplay=true' "$(APPLICATIONS)/wuwa-tappo.desktop"),no,yes)
SETTINGS_ENTRY ?= $(if $(shell grep -sx 'NoDisplay=true' "$(APPLICATIONS)/wuwa-tappo-settings.desktop"),no,yes)

reconfigure_effects = qdbus=qdbus6; command -v "$$qdbus" > /dev/null || qdbus=qdbus-qt6; command -v "$$qdbus" > /dev/null || qdbus=qdbus; \
	for effect in $(1); do "$$qdbus" org.kde.KWin /Effects org.kde.kwin.Effects.reconfigureEffect $$effect 2> /dev/null || true; done

.PHONY: all runtime prefix webview2 app ole32 service corners-exclusion remove-corners-exclusion blur-exclusion remove-blur-exclusion wine-leftovers menu-entry launcher settings-entry autostart desktop-shortcut logout-script install uninstall clean

# all: build/tappo-input.exe.so
all: build/tappo-input.exe.so build/tappo-menu.dll

build/$(WINE_PACKAGE):
	mkdir -p build
	curl -fL -C - --retry 5 --retry-all-errors --retry-delay 2 -o "$@.part" "$(WINE_PACKAGE_URL)"
	echo "$(WINE_PACKAGE_SHA256)  $@.part" | sha256sum -c --quiet || { rm -f "$@.part"; exit 1; }
	mv "$@.part" "$@"

# $(RUNTIME_STAMP): build/$(WINE_PACKAGE) runtime/patch-runtime.py build/above-fullscreen
$(RUNTIME_STAMP): build/$(WINE_PACKAGE) runtime/patch-runtime.py
	rm -rf $(RUNTIME) build/wine-extract
	mkdir -p build/wine-extract
	tar --zstd -xf build/$(WINE_PACKAGE) -C build/wine-extract usr
	mv build/wine-extract/usr $(RUNTIME)
	rmdir build/wine-extract
#	python3 -I runtime/patch-runtime.py $(RUNTIME) $(if $(filter no,$(ABOVE_FULLSCREEN)),--no-above-fullscreen)
	python3 -I runtime/patch-runtime.py $(RUNTIME)
	ln -s wineserver $(RUNTIME)/bin/tappo-wineserver
	touch $@

# build/above-fullscreen: FORCE
# 	@case "$(ABOVE_FULLSCREEN)" in yes | no) ;; *) echo "ABOVE_FULLSCREEN has to be yes or no" >&2; exit 1 ;; esac
# 	@mkdir -p build
# 	@[ "$$(cat $@ 2> /dev/null)" = "$(ABOVE_FULLSCREEN)" ] || echo "$(ABOVE_FULLSCREEN)" > $@

runtime: $(RUNTIME_STAMP)

# build/tappo-input.exe.so: helper/tappo-input.c $(RUNTIME_STAMP)
build/tappo-input.exe.so: helper/tappo-input.c helper/tappo-menu.h $(RUNTIME_STAMP)
	"$(CURDIR)/$(RUNTIME)/bin/winegcc" -m64 -O2 -Wall -o build/tappo-input.exe $< -luser32 -lwin32u

# Tappo keeps the library loaded until it quits, and a later hook by the same name would use the loaded one with the new build's offsets, so each build gets a name of its own.
build/tappo-menu.dll: helper/tappo-menu.c helper/tappo-menu.h helper/tappo-menu.spec helper/align-dll.py $(RUNTIME_STAMP)
	"$(CURDIR)/$(RUNTIME)/bin/winegcc" -m64 -O2 -Wall -shared -o build/tappo-menu-new.dll helper/tappo-menu.spec helper/tappo-menu.c -luser32
	python3 -I helper/align-dll.py build/tappo-menu-new.dll.so
	name="tappo-menu-$$(sha256sum build/tappo-menu-new.dll.so | cut -c1-12).dll"; \
	mv build/tappo-menu-new.dll.so "build/$$name" && ln -sfn "$$name" $@ && \
	find build -maxdepth 1 -name 'tappo-menu-*.dll' ! -name "$$name" -delete

# make app lets winemenubuilder run for Tappo's icon, and it would also hand six Windows file types to this prefix under the system's Wine.
# Kuro's installer always puts a shortcut on the desktop, and Wine links the prefix's Desktop to the real one, so the prefix gets a folder of its own.
prefix: $(RUNTIME_STAMP)
	mkdir -p "$(WINEPREFIX)"
	[ -f "$(WINEPREFIX)/system.reg" ] || $(WINE_ENV) WINEDLLOVERRIDES="mscoree=;winemenubuilder.exe=" "$(WINE)" wineboot -u
	$(WINE_ENV) "$(WINE)" winecfg -v win10
	$(WINE_ENV) "$(WINE)" reg add 'HKCU\Software\Wine\AppDefaults\msedgewebview2.exe' /v Version /t REG_SZ /d win8 /f
	$(WINE_ENV) "$(WINE)" reg add 'HKCU\Software\Wine\X11 Driver' /v ScreenDepth /t REG_SZ /d 32 /f
	$(WINE_ENV) "$(WINE)" reg add 'HKCU\Software\Wine\FileOpenAssociations' /v Enable /t REG_SZ /d N /f
	for desktop in "$(WINEPREFIX)"/drive_c/users/*/Desktop; do [ ! -L "$$desktop" ] || { rm -f "$$desktop" && mkdir "$$desktop"; }; done

webview2: $(RUNTIME_STAMP)
	@[ -n "$(WEBVIEW2_INSTALLER)" ] || { echo 'set WEBVIEW2_INSTALLER to the WebView2 standalone installer (x64)' >&2; exit 1; }
	$(WINE_ENV) "$(WINE)" "$(WEBVIEW2_INSTALLER)" /silent /install

app: $(RUNTIME_STAMP)
	@[ -n "$(TAPPO_INSTALLER)" ] || { echo 'set TAPPO_INSTALLER to WuwaTappo-global_<version>_x64-setup.exe' >&2; exit 1; }
	$(WINE_ENV) WINEDLLOVERRIDES=winemenubuilder.exe=b "$(WINE)" "$(TAPPO_INSTALLER)"

# Setting up a prefix queues a stock ole32 to replace the in-use one at the next session start, so start one before copying.
ole32: $(RUNTIME_STAMP)
	python3 -I ole32/patch-ole32.py $(RUNTIME)/lib/wine/x86_64-windows/ole32.dll build/ole32.dll $(OLE32_SHA256)
	WINEPREFIX="$(WINEPREFIX)" "$(WINESERVER)" -k 2> /dev/null || true
	$(WINE_ENV) "$(WINE)" reg add 'HKCU\Software\Wine\AppDefaults\WuwaTappo.exe\DllOverrides' /v ole32 /t REG_SZ /d native,builtin /f
	cp build/ole32.dll "$(WINEPREFIX)/drive_c/windows/system32/ole32.dll"

# service: build/tappo-input.exe.so
service: build/tappo-input.exe.so build/tappo-menu.dll
	mkdir -p "$(UNIT_DIR)"
	sed -e 's|@PROJECT@|$(CURDIR)|' -e 's|@WINEPREFIX@|$(WINEPREFIX)|' systemd/tappo-bridge.service.in > "$(UNIT_DIR)/tappo-bridge.service"
	systemctl --user daemon-reload
	systemctl --user enable tappo-bridge.service
	systemctl --user restart tappo-bridge.service

corners-exclusion:
	current="$$(kreadconfig6 --file kwinrc --group Round-Corners --key Exclusions 2> /dev/null)"; \
	case ",$$current," in *,wuwatappo.exe,*) ;; *) kwriteconfig6 --file kwinrc --group Round-Corners --key Exclusions "$${current:+$$current,}wuwatappo.exe" ;; esac; \
	$(call reconfigure_effects,kwin4_effect_shapecorners)

remove-corners-exclusion:
	current="$$(kreadconfig6 --file kwinrc --group Round-Corners --key Exclusions 2> /dev/null)"; \
	kept="$$(printf '%s\n' "$$current" | tr ',' '\n' | grep -vxF wuwatappo.exe | paste -sd ,)"; \
	[ "$$kept" = "$$current" ] || kwriteconfig6 --file kwinrc --group Round-Corners --key Exclusions "$$kept"; \
	$(call reconfigure_effects,kwin4_effect_shapecorners)

# Better Blur's force blur covers a window's whole rectangle and ignores its X shape, and Tappo's windows are screen-sized.
# Only the "all except these" mode.
blur-exclusion:
	for group in Effect-better-blur-dx Effect-blurplus; do \
		[ "$$(kreadconfig6 --file kwinrc --group $$group --key BlurMatching 2> /dev/null)" = false ] || continue; \
		current="$$(kreadconfig6 --file kwinrc --group $$group --key WindowClasses 2> /dev/null)"; \
		printf '%s\n' "$$current" | grep -qxF wuwatappo.exe && continue; \
		kwriteconfig6 --file kwinrc --group $$group --key WindowClasses "$$(printf '%s\n%s' "$$current" wuwatappo.exe | sed '/./,$$!d')"; \
	done; \
	$(call reconfigure_effects,better_blur_dx forceblur forceblur_x11)

remove-blur-exclusion:
	for group in Effect-better-blur-dx Effect-blurplus; do \
		[ "$$(kreadconfig6 --file kwinrc --group $$group --key BlurMatching 2> /dev/null)" = false ] || continue; \
		current="$$(kreadconfig6 --file kwinrc --group $$group --key WindowClasses 2> /dev/null)"; \
		printf '%s\n' "$$current" | grep -qxF wuwatappo.exe || continue; \
		kwriteconfig6 --file kwinrc --group $$group --key WindowClasses "$$(printf '%s\n' "$$current" | grep -vxF wuwatappo.exe)"; \
	done; \
	$(call reconfigure_effects,better_blur_dx forceblur forceblur_x11)

wine-leftovers:
	rm -f "$(APPLICATIONS)/wine/Programs/WuwaTappoGlobal/Wuwa Tappo.desktop" "$(HOME)/.config/menus/applications-merged/wine-Programs-WuwaTappoGlobal-Wuwa Tappo.menu" "$(HOME)/.local/share/desktop-directories/wine-Programs-WuwaTappoGlobal.directory"
	[ ! -d "$(APPLICATIONS)/wine/Programs/WuwaTappoGlobal" ] || rmdir --ignore-fail-on-non-empty "$(APPLICATIONS)/wine/Programs/WuwaTappoGlobal"
	! grep -qsF '"WINEPREFIX=$(WINEPREFIX)"' "$(DESKTOP_DIR)/Wuwa Tappo.desktop" || rm -f "$(DESKTOP_DIR)/Wuwa Tappo.desktop"
	! grep -qsaF 'WuwaTappoGlobal' "$(DESKTOP_DIR)/Wuwa Tappo.lnk" || rm -f "$(DESKTOP_DIR)/Wuwa Tappo.lnk"
	grep -lsF '"WINEPREFIX=$(WINEPREFIX)"' "$(APPLICATIONS)"/wine-extension-*.desktop | xargs -r -d '\n' rm -f

# Kept apart from launcher, which needs the runtime, so tappo-settings can redo the entries without ever starting a rebuild under a running Tappo.
# A desktop action can't ask for a terminal, so without the window there's no Linux Settings action to offer.
menu-entry:
	mkdir -p "$(APPLICATIONS)"
#	sed -e 's|@PROJECT@|$(CURDIR)|' -e 's|@WINEPREFIX@|$(WINEPREFIX)|' -e 's|@NO_DISPLAY@|$(if $(filter no,$(MENU_ENTRY)),true,false)|' runtime/wuwa-tappo.desktop.in > "$(APPLICATIONS)/wuwa-tappo.desktop"
	if python3 -I settings/tappo-settings.py has-window; then no_window=; else no_window='/^Actions=/d; /^\[Desktop Action settings\]/,$$d'; fi; \
	sed -e 's|@PROJECT@|$(CURDIR)|' -e 's|@WINEPREFIX@|$(WINEPREFIX)|' -e 's|@NO_DISPLAY@|$(if $(filter no,$(MENU_ENTRY)),true,false)|' -e "$$no_window" runtime/wuwa-tappo.desktop.in > "$(APPLICATIONS)/wuwa-tappo.desktop"
	update-desktop-database "$(APPLICATIONS)"
	! command -v kbuildsycoca6 > /dev/null || kbuildsycoca6 2> /dev/null

# launcher: $(RUNTIME_STAMP) wine-leftovers
launcher: $(RUNTIME_STAMP) wine-leftovers menu-entry
#	mkdir -p "$(APPLICATIONS)"
#	sed -e 's|@PROJECT@|$(CURDIR)|' -e 's|@WINEPREFIX@|$(WINEPREFIX)|' -e 's|@NO_DISPLAY@|$(if $(filter no,$(MENU_ENTRY)),true,false)|' runtime/wuwa-tappo.desktop.in > "$(APPLICATIONS)/wuwa-tappo.desktop"
	[ -z "$(WINE_ICON)" ] || install -Dm644 "$(WINE_ICON)" "$(ICONS)/256x256/apps/wuwa-tappo.png"
	$(WINE_ENV) "$(WINE)" reg add 'HKCU\Software\Wine\DllOverrides' /v winemenubuilder.exe /t REG_SZ /d '' /f
#	update-desktop-database "$(APPLICATIONS)"
#	! command -v kbuildsycoca6 > /dev/null || kbuildsycoca6 2> /dev/null
	xdg-mime default wuwa-tappo.desktop x-scheme-handler/wuwa-buddy

# Without the window's Qt pieces the entry opens the terminal menu instead, so it always works.
settings-entry:
	mkdir -p "$(APPLICATIONS)" "$(BIN_DIR)"
	ln -sfn "$(CURDIR)/settings/tappo-settings.py" "$(BIN_DIR)/tappo-settings"
	if python3 -I settings/tappo-settings.py has-window; then mode=window terminal=false; else mode=menu terminal=true; fi; \
	sed -e 's|@PROJECT@|$(CURDIR)|' -e "s|@MODE@|$$mode|" -e "s|@TERMINAL@|$$terminal|" -e 's|@NO_DISPLAY@|$(if $(filter no,$(SETTINGS_ENTRY)),true,false)|' runtime/wuwa-tappo-settings.desktop.in > "$(APPLICATIONS)/wuwa-tappo-settings.desktop"
	python3 -I settings/settings-icon.py "$(ICONS)/256x256/apps/wuwa-tappo.png" "$(ICONS)/scalable/apps/wuwa-tappo-settings.svg"
	update-desktop-database "$(APPLICATIONS)"
	! command -v kbuildsycoca6 > /dev/null || kbuildsycoca6 2> /dev/null

# autostart: launcher
autostart: menu-entry
	mkdir -p "$(AUTOSTART)"
	sed -e '/^NoDisplay=/d' "$(APPLICATIONS)/wuwa-tappo.desktop" > "$(AUTOSTART)/wuwa-tappo.desktop"

# Plasma and GNOME only start a desktop file from the desktop once it's executable, and GNOME also wants it marked trusted.
# desktop-shortcut: launcher
desktop-shortcut: menu-entry
	mkdir -p "$(DESKTOP_DIR)"
	sed -e '/^NoDisplay=/d' "$(APPLICATIONS)/wuwa-tappo.desktop" > "$(DESKTOP_DIR)/wuwa-tappo.desktop"
	chmod +x "$(DESKTOP_DIR)/wuwa-tappo.desktop"
	gio set "$(DESKTOP_DIR)/wuwa-tappo.desktop" metadata::trusted true 2> /dev/null || true

logout-script:
	mkdir -p "$(LOGOUT_SCRIPTS)"
	ln -sfn "$(CURDIR)/runtime/tappo-quit" "$(LOGOUT_SCRIPTS)/00-wuwa-tappo-quit"

# install: ole32 service launcher logout-script
install: ole32 service launcher settings-entry logout-script

uninstall: wine-leftovers
	systemctl --user disable --now tappo-bridge.service 2> /dev/null || true
#	rm -f "$(UNIT_DIR)/tappo-bridge.service" "$(APPLICATIONS)/wuwa-tappo.desktop" "$(AUTOSTART)/wuwa-tappo.desktop" "$(DESKTOP_DIR)/wuwa-tappo.desktop" "$(LOGOUT_SCRIPTS)/00-wuwa-tappo-quit" "$(ICONS)/256x256/apps/wuwa-tappo.png"
#	rm -f "$(UNIT_DIR)/tappo-bridge.service" "$(APPLICATIONS)/wuwa-tappo.desktop" "$(APPLICATIONS)/wuwa-tappo-settings.desktop" "$(AUTOSTART)/wuwa-tappo.desktop" "$(DESKTOP_DIR)/wuwa-tappo.desktop" "$(LOGOUT_SCRIPTS)/00-wuwa-tappo-quit" "$(ICONS)/256x256/apps/wuwa-tappo.png"
	rm -f "$(UNIT_DIR)/tappo-bridge.service" "$(APPLICATIONS)/wuwa-tappo.desktop" "$(APPLICATIONS)/wuwa-tappo-settings.desktop" "$(AUTOSTART)/wuwa-tappo.desktop" "$(DESKTOP_DIR)/wuwa-tappo.desktop" "$(LOGOUT_SCRIPTS)/00-wuwa-tappo-quit" "$(ICONS)/256x256/apps/wuwa-tappo.png" "$(ICONS)/scalable/apps/wuwa-tappo-settings.svg"
	busctl --user call org.kde.kglobalaccel /kglobalaccel org.kde.KGlobalAccel unregister ss wuwa-tappo-settings.desktop _launch > /dev/null 2>&1 || true
	[ "$$(readlink "$(BIN_DIR)/tappo-settings")" != "$(CURDIR)/settings/tappo-settings.py" ] || rm -f "$(BIN_DIR)/tappo-settings"
	rm -f "$(ICONS)"/*/apps/*_WuwaTappo.0.png
	rm -rf "$(APPLICATIONS)/wine/Programs/WuwaTappoGlobal"
	systemctl --user daemon-reload
	update-desktop-database "$(APPLICATIONS)"
	! command -v kbuildsycoca6 > /dev/null || kbuildsycoca6 2> /dev/null

clean:
	rm -rf build

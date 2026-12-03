const settingsWindow = workspace.windowList().find(window => window.resourceClass === 'wuwa-tappo.settings.qml');
if (settingsWindow) {
	settingsWindow.minimized = false;
	workspace.activeWindow = settingsWindow;
}

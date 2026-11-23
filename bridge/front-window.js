// tappo-bridge loads this into KWin to hear which window is in front and whether it's fullscreen, since Wayland windows never reach Xwayland.
const BRIDGE = 'io.github.alphaproject1998.TappoBridge';
const BRIDGE_PATH = '/io/github/alphaproject1998/TappoBridge';

let reported = null;

// Tappo's own test on Windows: at least 98% of the screen covered, with every edge within 8 px.
function covers(frame, area) {
	const width = Math.min(frame.x + frame.width, area.x + area.width) - Math.max(frame.x, area.x);
	const height = Math.min(frame.y + frame.height, area.y + area.height) - Math.max(frame.y, area.y);
	if (width <= 0 || height <= 0 || width * height < area.width * area.height * 0.98) return false;
	return Math.abs(frame.x - area.x) <= 8 && Math.abs(frame.y - area.y) <= 8
		&& Math.abs(frame.x + frame.width - area.x - area.width) <= 8
		&& Math.abs(frame.y + frame.height - area.y - area.height) <= 8;
}

// noBorder stands in for Tappo's no caption or frame; maximized and snapped windows keep their caption on Windows, so they never count.
// KWin keeps a normal window off the panels, where Windows would let a borderless game over the taskbar.
// So filling what the panels leave counts, and so does a screen-sized window KWin pushed into that space.
function coversScreen(window) {
	if (window.specialWindow || !window.noBorder || window.maximizeMode !== 0 || window.tile || !window.output) return false;
	const screen = window.output.geometry;
	const free = workspace.clientArea(KWin.MaximizeArea, window);
	const frame = window.frameGeometry;
	const pushed = Math.abs(frame.x - free.x) <= 8 && Math.abs(frame.y - free.y) <= 8
		&& Math.abs(frame.width - screen.width) <= 8 && Math.abs(frame.height - screen.height) <= 8;
	return covers(frame, screen) || covers(frame, free) || pushed;
}

function report() {
	const active = workspace.activeWindow;
	const front = JSON.stringify({
		fullscreen: Boolean(active && !active.minimized && (active.fullScreen || coversScreen(active))),
		pid: active ? active.pid : 0,
		resourceClass: active ? active.resourceClass : '',
		output: active && active.output ? active.output.name : '',
	});
	if (front === reported) return;
	reported = front;
	callDBus(BRIDGE, BRIDGE_PATH, BRIDGE, 'Front', front);
}

function watch(window) {
	window.fullScreenChanged.connect(report);
	window.minimizedChanged.connect(report);
	window.outputChanged.connect(report);
	window.frameGeometryChanged.connect(report);
	window.maximizedChanged.connect(report);
	window.decorationPolicyChanged.connect(report);
	window.tileChanged.connect(report);
}

workspace.windowAdded.connect(window => {
	watch(window);
	report();
});
workspace.windowActivated.connect(report);
workspace.windowRemoved.connect(report);
workspace.windowList().forEach(watch);
report();

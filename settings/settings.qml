import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
	id: window

	readonly property string marker: 'tappo-settings:'
	readonly property string dataUrl: 'file://' + Qt.application.arguments[Qt.application.arguments.length - 2]
	readonly property string statusUrl: 'file://' + Qt.application.arguments[Qt.application.arguments.length - 1]
	readonly property int gutter: 24
	readonly property color negative: '#da4453'
	readonly property color neutral: '#f67400'
	readonly property color positive: '#27ae60'
	// Tappo's own blue, from its icon, marks where you are and what you've changed; everything else follows the desktop's colours.
	readonly property color accent: '#3d6fe0'
	readonly property var groupIcons: ({
		status: 'utilities-system-monitor', integration: 'preferences-desktop', fullscreen: 'view-fullscreen', input: 'input-keyboard',
		cursor: 'input-mouse', copy: 'window-duplicate', screens: 'video-display', updates: 'update-none', launch: 'system-run',
		advanced: 'configure',
	})
	property var status: null
	property string statusJson: ''
	property var logs: ({ bridge: '', tappo: '' })
	property string logChoice: 'bridge'
	property bool keepEdits: false
	property string busyText: 'Applying'
	property var snapshot: ({ revision: -1, tappoRunning: false, groups: [], settings: [], input: { text: '', command: '' }, errors: [], keyNames: {} })
	property var edits: ({})
	property string currentGroup: ''
	property int waitingFor: -1
	property bool closeAfterApply: false
	property bool discarding: false
	readonly property int editCount: Object.keys(edits).length
	readonly property bool applying: waitingFor >= 0
	readonly property bool editsValid: Object.keys(edits).every(key => valid(settingNamed(key), edits[key]))
	readonly property var pageSettings: snapshot.settings.filter(setting => setting.group === currentGroup && setting.available)
	readonly property string pageTitle: (snapshot.groups.find(group => group.id === currentGroup) || { title: '' }).title
	readonly property bool showingStatus: currentGroup === 'status'

	title: 'Wuwa Tappo Settings'
	width: 960
	height: 660
	minimumWidth: 680
	minimumHeight: 440
	visible: false

	function settingNamed(key) {
		return snapshot.settings.find(setting => setting.key === key);
	}

	function valueOf(setting) {
		return setting.key in edits ? edits[setting.key] : setting.value;
	}

	function shown(setting, value) {
		if (setting.kind === 'bool') return value === 'yes' ? 'on' : 'off';
		if (value === '') return setting.kind === 'shortcut' ? 'none' : 'empty';
		return setting.unit ? `${value} ${setting.unit}` : value;
	}

	function shortcutText(modifiers, name) {
		const parts = [];
		if (modifiers & Qt.MetaModifier) parts.push('Meta');
		if (modifiers & Qt.ControlModifier) parts.push('Ctrl');
		if (modifiers & Qt.AltModifier) parts.push('Alt');
		if (modifiers & Qt.ShiftModifier) parts.push('Shift');
		return [...parts, name].join('+');
	}

	function valid(setting, value) {
		if (!setting) return false;
		if (setting.kind === 'number') return /^(\d+\.?\d*|\.\d+)$/.test(value);
		if (setting.kind === 'integer') return /^\d+$/.test(value);
		return true;
	}

	// A setting another one has switched off stays greyed out until that one is changed back, in this window too.
	function blockedNote(setting) {
		if (setting.pinned) return setting.pinned;
		const needs = setting.requires;
		if (!needs) return '';
		const other = settingNamed(needs.key);
		return other && valueOf(other) !== needs.value ? needs.note : '';
	}

	function edit(setting, value) {
		const changed = Object.assign({}, edits);
		if (value === setting.value) {
			delete changed[setting.key];
		} else {
			changed[setting.key] = value;
		}
		edits = changed;
	}

	function resetPage() {
		const changed = Object.assign({}, edits);
		for (const setting of pageSettings) {
			if (setting.pinned) continue;
			if (setting.default === setting.value) {
				delete changed[setting.key];
			} else {
				changed[setting.key] = setting.default;
			}
		}
		edits = changed;
	}

	function load(handle) {
		readJson(dataUrl, handle);
	}

	function readJson(url, handle) {
		const request = new XMLHttpRequest();
		request.onreadystatechange = () => {
			if (request.readyState !== XMLHttpRequest.DONE) return;
			let data;
			try {
				data = JSON.parse(request.responseText);
			} catch (error) {
				return;
			}
			handle(data);
		};
		request.open('GET', url);
		request.send();
	}

	function showStatus(data) {
		logs = data.logs;
		// Rebuilding the rows every few seconds would flicker their buttons, so only a real change replaces them.
		const shown = JSON.stringify([data.tappo, data.rows, data.files]);
		if (shown === statusJson) return;
		statusJson = shown;
		status = data;
	}

	function show(data) {
		snapshot = data;
		if (!data.groups.some(group => group.id === currentGroup) && data.groups.length) currentGroup = data.groups[0].id;
	}

	function requestApply() {
		if (!editCount || !editsValid || applying) return;
		if (snapshot.tappoRunning && Object.keys(edits).some(key => settingNamed(key).restartsTappo)) {
			restartDialog.open();
		} else {
			send(false);
		}
	}

	// tappo-settings reads these lines off stderr, applies them and writes the data file again with a new revision.
	function act(action, label) {
		if (applying) return;
		keepEdits = true;
		busyText = label;
		waitingFor = snapshot.revision;
		console.info(marker + JSON.stringify({ action: action }));
		poll.start();
	}

	function send(restart) {
		busyText = 'Applying';
		waitingFor = snapshot.revision;
		console.info(marker + JSON.stringify({ set: edits, restart: restart }));
		poll.start();
	}

	Component.onCompleted: {
		// Wayland's app id is built from this when the window first shows, and the settings entry's StartupWMClass matches it, so the taskbar gives the window that entry's name and icon instead of the qml tool's.
		Qt.application.domain = 'settings.wuwa-tappo';
		visible = true;
		load(show);
	}

	onClosing: close => {
		if (discarding || !editCount) return;
		close.accepted = false;
		closeDialog.open();
	}

	Shortcut {
		sequence: StandardKey.Save
		onActivated: window.requestApply()
	}

	Timer {
		id: poll
		interval: 200
		repeat: true
		onTriggered: window.load(data => {
			if (data.revision === window.waitingFor) return;
			poll.stop();
			if (!window.keepEdits) window.edits = ({});
			window.keepEdits = false;
			window.waitingFor = -1;
			window.readJson(window.statusUrl, window.showStatus);
			window.show(data);
			if (window.closeAfterApply && !data.errors.length) Qt.quit();
			window.closeAfterApply = false;
		})
	}

	Timer {
		interval: 2000
		repeat: true
		running: true
		triggeredOnStart: true
		onTriggered: window.readJson(window.statusUrl, window.showStatus)
	}

	header: Pane {
		visible: window.snapshot.errors.length > 0 && !window.applying

		Label {
			width: parent.width
			text: window.snapshot.errors.join('\n')
			color: window.negative
			wrapMode: Text.Wrap
		}
	}

	RowLayout {
		anchors.fill: parent
		spacing: 0

		Rectangle {
			Layout.fillHeight: true
			Layout.preferredWidth: 230
			color: window.palette.base

			RowLayout {
				id: brand

				anchors.left: parent.left
				anchors.right: parent.right
				anchors.top: parent.top
				anchors.margins: 16
				spacing: 10

				Image {
					Layout.preferredWidth: 36
					Layout.preferredHeight: 36
					source: window.snapshot.icon || ''
					sourceSize.width: 72
					sourceSize.height: 72
					smooth: true
					visible: source !== ''
				}

				ColumnLayout {
					Layout.fillWidth: true
					spacing: 0

					Label {
						text: 'Wuwa Tappo'
						font.bold: true
					}

					Label {
						text: 'On Linux'
						opacity: 0.6
						font.pointSize: Qt.application.font.pointSize * 0.9
					}
				}
			}

			ListView {
				anchors.left: parent.left
				anchors.right: parent.right
				anchors.bottom: parent.bottom
				anchors.top: brand.bottom
				anchors.topMargin: 14
				model: window.snapshot.groups
				clip: true

				delegate: ItemDelegate {
					id: groupItem

					required property var modelData

					width: ListView.view.width
					text: modelData.title
					icon.name: window.groupIcons[modelData.id] || ''
					highlighted: modelData.id === window.currentGroup
					onClicked: window.currentGroup = modelData.id

					Rectangle {
						anchors.left: parent.left
						anchors.verticalCenter: parent.verticalCenter
						width: 3
						height: parent.height - 12
						radius: 1.5
						color: window.accent
						visible: groupItem.highlighted
					}
				}
			}
		}

		ToolSeparator {
			Layout.fillHeight: true
			padding: 0
		}

		ScrollView {
			id: page

			Layout.fillWidth: true
			Layout.fillHeight: true
			contentWidth: availableWidth

			ColumnLayout {
				width: page.availableWidth
				spacing: 20

				Label {
					Layout.fillWidth: true
					Layout.topMargin: window.gutter
					Layout.leftMargin: window.gutter
					Layout.rightMargin: window.gutter
					visible: !window.showingStatus
					text: window.pageTitle
					font.bold: true
					font.pointSize: Qt.application.font.pointSize * 1.4
				}

				ColumnLayout {
					Layout.fillWidth: true
					Layout.topMargin: window.gutter
					Layout.leftMargin: window.gutter
					Layout.rightMargin: window.gutter
					visible: window.showingStatus && window.status !== null
					spacing: 22

					RowLayout {
						Layout.fillWidth: true
						spacing: 18

						Item {
							Layout.preferredWidth: 76
							Layout.preferredHeight: 76
							Layout.alignment: Qt.AlignTop

							Image {
								anchors.fill: parent
								source: window.snapshot.icon || ''
								sourceSize.width: 152
								sourceSize.height: 152
								smooth: true
								opacity: window.status && window.status.tappo.running ? 1 : 0.4
							}

							Rectangle {
								anchors.right: parent.right
								anchors.bottom: parent.bottom
								anchors.margins: -3
								width: 22
								height: 22
								radius: 11
								color: window.status && window.status.tappo.running ? window.positive : window.palette.mid
								border.width: 4
								border.color: window.palette.window
							}
						}

						ColumnLayout {
							Layout.fillWidth: true
							spacing: 4

							Label {
								Layout.fillWidth: true
								text: window.status ? window.status.tappo.title : ''
								font.pointSize: Qt.application.font.pointSize * 1.5
								font.weight: Font.DemiBold
								wrapMode: Text.Wrap
							}

							Label {
								Layout.fillWidth: true
								text: window.status ? window.status.tappo.text : ''
								opacity: 0.7
								wrapMode: Text.Wrap
							}
						}

						Button {
							visible: window.status !== null && window.status.tappo.running
							text: 'Restart Tappo'
							icon.name: 'view-refresh'
							enabled: !window.applying
							onClicked: window.act('restart-tappo', 'Restarting Tappo')
						}

						Button {
							visible: window.status !== null && window.status.tappo.running
							text: 'Quit Tappo'
							icon.name: 'application-exit'
							enabled: !window.applying
							onClicked: window.act('quit-tappo', 'Quitting Tappo')
						}

						Button {
							visible: window.status !== null && !window.status.tappo.running
							text: 'Start Tappo'
							icon.name: 'media-playback-start'
							highlighted: true
							enabled: !window.applying
							onClicked: window.act('start-tappo', 'Starting Tappo')
						}
					}

					ColumnLayout {
						Layout.fillWidth: true
						spacing: 0

						Repeater {
							model: window.status ? window.status.rows : []

							delegate: ColumnLayout {
								id: piece

								required property var modelData
								required property int index

								Layout.fillWidth: true
								spacing: 0

								Rectangle {
									Layout.fillWidth: true
									Layout.preferredHeight: 1
									color: window.palette.windowText
									opacity: 0.12
									visible: piece.index > 0
								}

								RowLayout {
									Layout.fillWidth: true
									Layout.topMargin: 12
									Layout.bottomMargin: 12
									spacing: 14

									Rectangle {
										Layout.alignment: Qt.AlignTop
										Layout.topMargin: 5
										implicitWidth: 10
										implicitHeight: 10
										radius: 5
										color: piece.modelData.state === 'good' ? window.positive : piece.modelData.state === 'warn' ? window.neutral : window.negative
									}

									Label {
										Layout.alignment: Qt.AlignTop
										Layout.preferredWidth: 150
										text: piece.modelData.label
										font.bold: true
									}

									ColumnLayout {
										Layout.fillWidth: true
										spacing: 6

										Label {
											Layout.fillWidth: true
											text: piece.modelData.text
											wrapMode: Text.Wrap
										}

										TextField {
											Layout.fillWidth: true
											visible: piece.modelData.command !== ''
											text: piece.modelData.command
											readOnly: true
											selectByMouse: true
										}
									}

									Button {
										Layout.alignment: Qt.AlignTop
										visible: piece.modelData.action !== ''
										text: piece.modelData.actionText
										enabled: !window.applying
										onClicked: window.act(piece.modelData.action, piece.modelData.action === 'restart-bridge' ? 'Restarting the bridge' : 'Restarting Tappo')
									}
								}
							}
						}
					}

					Label {
						text: 'Where things are'
						font.bold: true
					}

					ColumnLayout {
						Layout.fillWidth: true
						Layout.topMargin: -10
						spacing: 6

						Repeater {
							model: window.status ? window.status.files : []

							delegate: RowLayout {
								id: place

								required property var modelData

								Layout.fillWidth: true
								spacing: 14

								Label {
									Layout.preferredWidth: 174
									text: place.modelData.label
									opacity: 0.7
								}

								Label {
									Layout.fillWidth: true
									text: place.modelData.there ? place.modelData.path : `${place.modelData.path}, not made yet`
									elide: Text.ElideMiddle
								}

								Button {
									text: 'Open folder'
									icon.name: 'folder-open'
									enabled: place.modelData.there
									onClicked: Qt.openUrlExternally('file://' + place.modelData.folder)
								}
							}
						}
					}

					RowLayout {
						Layout.fillWidth: true

						Label {
							Layout.fillWidth: true
							text: 'Recent output'
							font.bold: true
						}

						TabBar {
							TabButton {
								width: implicitWidth
								text: 'Bridge'
								onClicked: window.logChoice = 'bridge'
							}

							TabButton {
								width: implicitWidth
								text: 'Tappo'
								onClicked: window.logChoice = 'tappo'
							}
						}
					}

					ScrollView {
						id: logScroll

						Layout.fillWidth: true
						Layout.preferredHeight: 260
						Layout.topMargin: -10

						TextArea {
							readOnly: true
							selectByMouse: true
							wrapMode: TextEdit.NoWrap
							font.family: 'monospace'
							font.pointSize: Qt.application.font.pointSize * 0.85
							text: window.logs[window.logChoice] || 'Nothing in the journal for this yet.'
							// The newest lines are at the bottom, which is where the view should sit.
							onTextChanged: Qt.callLater(() => logScroll.ScrollBar.vertical.position = 1 - logScroll.ScrollBar.vertical.size)
						}
					}

					RowLayout {
						Layout.fillWidth: true
						spacing: 14

						Button {
							text: 'Collect a bug report'
							icon.name: 'tools-report-bug'
							enabled: !window.applying
							onClicked: window.act('report', 'Collecting a bug report')
						}

						Label {
							Layout.fillWidth: true
							text: 'Gathers what a GitHub issue needs into one file in your home folder, with personal details taken out, and opens it for a read first.'
							wrapMode: Text.Wrap
							opacity: 0.7
						}
					}
				}

				Repeater {
					model: window.pageSettings

					delegate: ColumnLayout {
						id: row

						required property var modelData
						readonly property string current: window.valueOf(modelData)
						readonly property string note: window.blockedNote(modelData)
						readonly property bool edited: modelData.key in window.edits
						readonly property bool bad: edited && !window.valid(modelData, current)

						Layout.fillWidth: true
						Layout.leftMargin: window.gutter
						Layout.rightMargin: window.gutter
						spacing: 4

						RowLayout {
							Layout.fillWidth: true
							spacing: 16

							ColumnLayout {
								Layout.fillWidth: true
								spacing: 2

								Label {
									Layout.fillWidth: true
									text: row.modelData.label
									font.bold: row.edited
									color: row.edited ? window.accent : window.palette.windowText
									wrapMode: Text.Wrap
								}

								Label {
									visible: text !== ''
									text: row.modelData.tag
									font.pointSize: Qt.application.font.pointSize * 0.85
									opacity: 0.6
								}
							}

							Loader {
								Layout.alignment: Qt.AlignRight | Qt.AlignTop
								enabled: row.note === '' && !window.applying
								sourceComponent: {
									switch (row.modelData.kind) {
										case 'bool':
											return switchControl;
										case 'choice':
											return choiceControl;
										case 'integer':
											return integerControl;
										case 'shortcut':
											return shortcutControl;
										default:
											return textControl;
									}
								}
							}
						}

						Label {
							Layout.fillWidth: true
							text: `${row.modelData.help} Default: ${window.shown(row.modelData, row.modelData.default)}.`.trim()
							wrapMode: Text.Wrap
							opacity: 0.7
						}

						Label {
							Layout.fillWidth: true
							visible: row.note !== ''
							text: row.note
							color: window.neutral
							wrapMode: Text.Wrap
						}

						Component {
							id: switchControl

							Switch {
								checked: row.current === 'yes'
								onToggled: window.edit(row.modelData, checked ? 'yes' : 'no')
							}
						}

						Component {
							id: choiceControl

							ComboBox {
								model: row.modelData.choices
								currentIndex: row.modelData.choices.indexOf(row.current)
								onActivated: index => window.edit(row.modelData, row.modelData.choices[index])
							}
						}

						Component {
							id: integerControl

							SpinBox {
								from: 0
								to: 100000
								editable: true
								value: parseInt(row.current) || 0
								onValueModified: window.edit(row.modelData, String(value))
							}
						}

						Component {
							id: shortcutControl

							RowLayout {
								spacing: 6

								Button {
									property bool recording: false

									Layout.preferredWidth: 200
									text: recording ? 'Press the keys' : row.current || 'None'
									highlighted: recording
									onClicked: {
										recording = true;
										forceActiveFocus();
									}
									onActiveFocusChanged: {
										if (!activeFocus) recording = false;
									}
									// Otherwise Ctrl+S would apply the page rather than be recorded.
									Keys.onShortcutOverride: event => event.accepted = recording
									Keys.onPressed: event => {
										if (!recording) return;
										event.accepted = true;
										if (event.key === Qt.Key_Escape && !event.modifiers) {
											recording = false;
											return;
										}
										// A modifier on its own has no name here, so recording waits for the key that goes with it.
										const name = window.snapshot.keyNames[event.key];
										if (!name) return;
										recording = false;
										window.edit(row.modelData, window.shortcutText(event.modifiers, name));
									}
								}

								Button {
									visible: row.current !== ''
									text: 'Clear'
									onClicked: window.edit(row.modelData, '')
								}
							}
						}

						Component {
							id: textControl

							RowLayout {
								spacing: 6

								TextField {
									Layout.preferredWidth: row.modelData.kind === 'number' ? 110 : 320
									text: row.current
									color: row.bad ? window.negative : window.palette.text
									placeholderText: row.modelData.kind === 'list' ? 'names, separated by commas' : row.modelData.kind === 'text' ? 'empty' : ''
									inputMethodHints: row.modelData.kind === 'number' ? Qt.ImhFormattedNumbersOnly : Qt.ImhNone
									selectByMouse: true
									onTextEdited: window.edit(row.modelData, text)
								}

								Label {
									visible: row.modelData.unit !== ''
									text: row.modelData.unit
								}
							}
						}
					}
				}

				ColumnLayout {
					Layout.fillWidth: true
					Layout.leftMargin: window.gutter
					Layout.rightMargin: window.gutter
					visible: window.currentGroup === 'integration' && window.snapshot.input.text !== ''
					spacing: 4

					Label {
						text: 'Keyboards and mice'
					}

					Label {
						Layout.fillWidth: true
						text: window.snapshot.input.text
						wrapMode: Text.Wrap
						opacity: 0.7
					}

					TextField {
						Layout.fillWidth: true
						visible: window.snapshot.input.command !== ''
						text: window.snapshot.input.command
						readOnly: true
						selectByMouse: true
					}
				}

				Item {
					Layout.preferredHeight: window.gutter
				}
			}
		}
	}

	footer: ToolBar {
		RowLayout {
			anchors.fill: parent
			anchors.leftMargin: 12
			anchors.rightMargin: 12
			spacing: 8

			BusyIndicator {
				visible: window.applying
				running: window.applying
				implicitWidth: 28
				implicitHeight: 28
			}

			Label {
				Layout.fillWidth: true
				elide: Text.ElideRight
				text: {
					if (window.applying) return window.busyText;
					if (!window.editCount) return '';
					if (!window.editsValid) return 'One of the numbers isn\'t a number yet';
					return window.editCount === 1 ? '1 change not applied yet' : `${window.editCount} changes not applied yet`;
				}
				opacity: 0.8
			}

			Button {
				text: 'Defaults'
				visible: !window.showingStatus
				enabled: !window.applying && window.pageSettings.length > 0
				onClicked: window.resetPage()
			}

			Button {
				text: 'Apply'
				highlighted: true
				enabled: window.editCount > 0 && window.editsValid && !window.applying
				onClicked: window.requestApply()
			}

			Button {
				text: 'Close'
				onClicked: window.close()
			}
		}
	}

	Dialog {
		id: restartDialog

		parent: Overlay.overlay
		anchors.centerIn: parent
		width: Math.min(window.width - 80, 480)
		modal: true
		title: 'Restart Tappo?'

		Label {
			width: restartDialog.availableWidth
			text: 'Tappo is running, and some of these only take effect when it next starts. Restarting it now takes a few seconds.'
			wrapMode: Text.Wrap
		}

		footer: DialogButtonBox {
			Button {
				text: 'Restart now'
				DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
				onClicked: window.send(true)
			}

			Button {
				text: 'When it next starts'
				DialogButtonBox.buttonRole: DialogButtonBox.ApplyRole
				onClicked: {
					restartDialog.close();
					window.send(false);
				}
			}

			Button {
				text: 'Cancel'
				DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
				onClicked: window.closeAfterApply = false
			}
		}
	}

	Dialog {
		id: closeDialog

		parent: Overlay.overlay
		anchors.centerIn: parent
		width: Math.min(window.width - 80, 480)
		modal: true
		title: 'Apply your changes?'

		Label {
			width: closeDialog.availableWidth
			text: window.editCount === 1 ? 'One change hasn\'t been applied yet.' : `${window.editCount} changes haven't been applied yet.`
			wrapMode: Text.Wrap
		}

		footer: DialogButtonBox {
			Button {
				text: 'Apply and close'
				enabled: window.editsValid
				DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
				onClicked: {
					window.closeAfterApply = true;
					window.requestApply();
				}
			}

			Button {
				text: 'Close without applying'
				DialogButtonBox.buttonRole: DialogButtonBox.DestructiveRole
				onClicked: {
					window.discarding = true;
					window.close();
				}
			}

			Button {
				text: 'Cancel'
				DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
			}
		}
	}
}

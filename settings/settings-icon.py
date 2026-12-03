#!/usr/bin/env python3
import base64
import math
import sys
from pathlib import Path

TEETH = 8
TIP_HALF = 0.16
ROOT_HALF = 0.24


def point(centre, radius, angle):
	return f'{centre + radius * math.cos(angle):.2f} {centre + radius * math.sin(angle):.2f}'


def gear(centre, radius):
	tip, root, hole = radius * 0.72, radius * 0.54, radius * 0.24
	step = 2 * math.pi / TEETH
	commands = []
	for tooth in range(TEETH):
		middle = tooth * step - math.pi / 2
		commands += [
			f'{"L" if tooth else "M"} {point(centre, root, middle - ROOT_HALF)}',
			f'L {point(centre, tip, middle - TIP_HALF)}',
			f'L {point(centre, tip, middle + TIP_HALF)}',
			f'L {point(centre, root, middle + ROOT_HALF)}',
			f'A {root:.2f} {root:.2f} 0 0 1 {point(centre, root, middle + step - ROOT_HALF)}',
		]
	commands.append('Z')
	# The even-odd rule leaves this second ring empty, which is the hole.
	commands.append(f'M {point(centre, hole, 0)} A {hole:.2f} {hole:.2f} 0 1 0 {point(centre, hole, math.pi)} A {hole:.2f} {hole:.2f} 0 1 0 {point(centre, hole, 0)} Z')
	return ' '.join(commands)


def main():
	if len(sys.argv) != 3:
		sys.exit('usage: settings-icon.py TAPPO_ICON_PNG OUTPUT_SVG')
	source, target = Path(sys.argv[1]), Path(sys.argv[2])
	parts = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="256" height="256" viewBox="0 0 256 256">']
	try:
		picture = base64.b64encode(source.read_bytes()).decode()
	except FileNotFoundError:
		picture = None
	if picture:
		parts.append(f'<image width="256" height="256" xlink:href="data:image/png;base64,{picture}"/>')
		centre, radius = 188, 62
	else:
		# Tappo's own icon only exists once its installer has run, so until then the badge is the whole icon.
		centre, radius = 128, 120
	parts += [
		f'<circle cx="{centre}" cy="{centre}" r="{radius - radius * 0.06:.2f}" fill="#31363b" stroke="#fcfcfc" stroke-width="{radius * 0.12:.2f}"/>',
		f'<path fill="#fcfcfc" fill-rule="evenodd" d="{gear(centre, radius)}"/>',
		'</svg>\n',
	]
	target.parent.mkdir(parents=True, exist_ok=True)
	target.write_text(''.join(parts))


main()

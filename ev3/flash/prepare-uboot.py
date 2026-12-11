"""Add COMODO's Left-button alternate boot to the pinned EV3 board code."""
import sys
from pathlib import Path

board = Path(sys.argv[1]) / "board/lego/ev3/legoev3.c"
source = board.read_text()
marker = "\tsetup_serial_number();\n"
if source.count(marker) != 1:
    raise SystemExit("unexpected U-Boot EV3 board source")
if "comodo_pybricks" not in source:
    source = source.replace(marker, marker + """
	/* Left is active-high on GP6[6]. Use it for the optional Pybricks
	 * payload. Right remains the EEPROM firmware-recovery button.
	 */
	clrsetbits_le32(&davinci_syscfg_regs->pinmux[14], 0xf0, 0x80);
	setbits_le32((void *)0x01e26088, 1U << 6); /* GPIO6/7 direction */
	if (readl((void *)0x01e26098) & (1U << 6)) {
		env_set("comodo_pybricks",
			"sf probe 0; if sf read 0xC1090000 0xE60000 0xB0000; "
			"then env set autostart yes; bootelf 0xC1090000; fi");
		env_set("bootcmd", "run comodo_pybricks; run flashargs; run flashboot");
	}
""")
    board.write_text(source)
